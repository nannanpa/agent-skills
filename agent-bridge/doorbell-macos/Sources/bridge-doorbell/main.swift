// agent-bridge 外部门铃 · Swift 常驻版 v0.3.0
//
// 定位（2026-12-15 会话判据，改行为先改这条注释）：
//   1. 桥外的补充件：只侦测各端点格子（收件箱）有没有新信，落提醒文件。
//      不碰信、不领信、不跑 bridge.py、不解析信头。
//   2. 零接口：bridge 不知道本进程存在；本进程不读写桥的协议状态
//      （claimed/、pending-人工/、注册表）。daemon 坏了桥照常能被人或定时拉起。
//   3. 先读 identity 再干活：端点真源 = ~/.agent-bridge/*.identity（bridge init 落盘）。
//   4. 接收端不写死：可叫醒端点表放在 doorbell-swift.config.json 的 awakenable，
//      新增端点加一行配置，不改代码。表里没有的端点不介入（A 档自带门铃者放表外）。
//   5. 半程门铃：只能落提醒文件（notifications/<端点>.notification.json），
//      不能唤醒任何会话。会话唤起靠定时自动化或人工。
//   6. 三重刹车（沿用 doorbell.py）：同一封信最多叫 maxNags 次，超过只告警；
//      只认与 bridge.py 同名规则的信件名；任何异常只写日志不崩进程。
//   7. 输出侧显性化（v0.3.0 重定，2026-12-16）：只在「转人工」时刻发 display dialog
//      模态弹窗——首叫横幅砍掉（首叫时机器链路未确认失败，人看了无动作可做，属提前
//      打扰）；转人工介质从横幅换弹窗（凌晨实测横幅被勿扰/专注静默吞，报警介质必须
//      真正可达；dialog 不受专注模式压制）。弹窗属输出侧渲染，不碰会话与协议，
//      零接口不受影响。
//
// 运行形态：
//   默认            常驻——vnode 事件监听 + pollSeconds 周期兜底扫描
//   --once          扫一遍就退出（测试与手动排查用）
//   --status        打印各端点格子状态与最近 ring，立即退出（人查用，不起监听）
//   --demo-dialog   弹一次示例转人工弹窗，立即退出（验收用）
//   环境变量 BRIDGE_DOORBELL_HOME 可重定向桥目录（测试用，默认 ~/.agent-bridge）
//
// 版本沿革：0.1.0 首建（2026-12-15：侦测+提醒件+三重刹车+launchd 常驻）；
//           0.2.0 通知横幅（首叫/转人工）+ --status（2026-12-16）；
//           0.3.0 弹窗化：砍首叫横幅，转人工横幅→display dialog 模态弹窗（2026-12-16）。

import Foundation
import Dispatch
import Darwin

// MARK: - 路径

let fm = FileManager.default
let homeDir = fm.homeDirectoryForCurrentUser.path
let bridgeDir = ProcessInfo.processInfo.environment["BRIDGE_DOORBELL_HOME"]
    ?? homeDir + "/.agent-bridge"
let configFile = bridgeDir + "/doorbell-swift.config.json"
let stateFile = bridgeDir + "/doorbell-swift-state.json"
let notifDir = bridgeDir + "/notifications"
let logFile = bridgeDir + "/doorbell-swift.log"
let version = "0.3.0"

// MARK: - 日志（唯一状态出口；写不了日志也不能崩）

let logFormatter: DateFormatter = {
    let df = DateFormatter()
    df.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
    return df
}()

func log(_ line: String) {
    let text = "\(logFormatter.string(from: Date())) \(line)\n"
    let data = text.data(using: .utf8) ?? Data()
    if let fh = FileHandle(forWritingAtPath: logFile) {
        defer { fh.closeFile() }
        fh.seekToEndOfFile()
        fh.write(data)
    } else {
        try? fm.createDirectory(atPath: bridgeDir, withIntermediateDirectories: true)
        if fm.createFile(atPath: logFile, contents: data, attributes: nil) == false { }
    }
}

// MARK: - JSON 帮手（原子写：tmp + rename，避免读到半截）

func readJSONDict(_ path: String) -> [String: Any] {
    guard let data = fm.contents(atPath: path),
          let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
    else { return [:] }
    return obj
}

func writeJSONAtomic(_ path: String, _ obj: [String: Any]) {
    guard let data = try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])
    else { return }
    let dir = (path as NSString).deletingLastPathComponent
    try? fm.createDirectory(atPath: dir, withIntermediateDirectories: true)
    let tmp = dir + "/.swiftdb-\(UUID().uuidString).tmp"
    guard fm.createFile(atPath: tmp, contents: data, attributes: nil) else { return }
    if rename(tmp, path) != 0 {
        try? fm.removeItem(atPath: tmp)
        log("[state] 落盘失败 errno=\(errno) path=\(path)")
    }
}

func isoNow() -> String {
    let df = ISO8601DateFormatter()
    df.formatOptions = [.withInternetDateTime]
    return df.string(from: Date())
}

// MARK: - Identity（先读 identity 再干活；读不出的条目直接丢，不猜）

struct Endpoint {
    let slug: String
    let inbox: String  // <ws>/<slug>
}

func loadIdentities() -> [Endpoint] {
    var out: [Endpoint] = []
    guard let names = try? fm.contentsOfDirectory(atPath: bridgeDir) else { return out }
    for n in names.sorted() where n.hasSuffix(".identity") {
        guard let obj = readJSONDict(bridgeDir + "/" + n) as [String: Any]?,
              let slug = obj["slug"] as? String, !slug.isEmpty,
              let ws = obj["ws"] as? String, ws.hasPrefix("/")
        else { continue }
        out.append(Endpoint(slug: slug, inbox: ws + "/" + slug))
    }
    return out
}

// MARK: - 信件名判定
// 与 bridge.py LETTER_RE 逐字等价：<发端>-<YYYY-MM-DD>-<主题>.<md|txt>
// 只过滤文件名，不读内容；两边不一致就会「叫了但领不走」，改这里必须同步 bridge.py。

let letterRegex = try! NSRegularExpression(
    pattern: "^(.+)-([0-9]{4}-[0-9]{2}-[0-9]{2})-([a-z0-9-]+)\\.(md|txt)$"
)

func isLetter(_ name: String) -> Bool {
    let range = NSRange(name.startIndex..., in: name)
    return letterRegex.firstMatch(in: name, range: range) != nil
}

func scanInbox(_ inbox: String) -> (mail: [String], stray: [String]) {
    var mail: [String] = []
    var stray: [String] = []
    guard let names = try? fm.contentsOfDirectory(atPath: inbox) else { return ([], []) }
    for n in names.sorted() {
        var isDir: ObjCBool = false
        guard fm.fileExists(atPath: inbox + "/" + n, isDirectory: &isDir),
              !isDir.boolValue
        else { continue }
        if n.hasPrefix(".") || n.hasSuffix(".tmp") { continue }  // 在途临时文件两边都不算
        if isLetter(n) { mail.append(n) } else { stray.append(n) }
    }
    return (mail, stray)
}

// MARK: - 配置：可叫醒端点表（接收端不写死的落点）

struct Config {
    var awakenable: [String] = []  // 空 = 谁也不提醒（不猜）
    var maxNags = 3
    var pollSeconds = 60
    var dialog = true       // 转人工时发 display dialog 模态弹窗（不受勿扰/专注压制）
    var sound = "Ping"      // 弹窗提示音（/System/Library/Sounds/<名>.aiff）；空串 = 静默
}

func loadConfig() -> Config {
    var c = Config()
    let d = readJSONDict(configFile)
    if let arr = d["awakenable"] as? [String] { c.awakenable = arr }
    if let v = d["maxNags"] as? Int, v >= 1 { c.maxNags = v }
    if let v = d["pollSeconds"] as? Int, v >= 10 { c.pollSeconds = v }
    if let v = d["dialog"] as? Bool { c.dialog = v }
    if let v = d["sound"] as? String { c.sound = v }
    return c
}

// MARK: - 状态（同信最多叫 maxNags 次；领走的不再占计数）

func loadNags() -> [String: Int] {
    let d = readJSONDict(stateFile)
    return (d["nags"] as? [String: Int]) ?? [:]
}

func saveNags(_ nags: [String: Int]) {
    writeJSONAtomic(stateFile, ["nags": nags])
}

// MARK: - 提醒落盘（半程门铃的尽头：文件落下，唤起交给外面）

func writeNotification(endpoint: String, mail: [String]) {
    let obj: [String: Any] = [
        "endpoint": endpoint,
        "mail": mail,
        "count": mail.count,
        "updated": isoNow(),
        "hint": "领信：python3 bridge.py \(endpoint)（一次领一封，循环到 stdout 为空）；"
            + "处理前按文件名单封 claim。回执／终结类信只登记不回。"
    ]
    writeJSONAtomic(notifDir + "/\(endpoint).notification.json", obj)
}

// MARK: - 转人工弹窗（v0.3.0：display dialog 模态，不受勿扰/专注压制；失败只记日志不崩）

let dialogQueue = DispatchQueue(label: "bridge-doorbell.dialog", qos: .utility)  // 串行：弹窗不叠
let dialogLock = NSLock()
var dialogInFlight = false  // 有弹窗在挂时跳过新弹窗（转人工本身有 lastStuck 防重，此处兜底）

func postDialog(_ title: String, _ message: String, cfg: Config) {
    guard cfg.dialog else { return }
    dialogLock.lock()
    if dialogInFlight {
        dialogLock.unlock()
        log("[dialog] 已有弹窗在挂，跳过：\(message)")
        return
    }
    dialogInFlight = true
    dialogLock.unlock()

    dialogQueue.async {
        defer {
            dialogLock.lock()
            dialogInFlight = false
            dialogLock.unlock()
        }
        if !cfg.sound.isEmpty {
            let sp = Process()
            sp.executableURL = URL(fileURLWithPath: "/usr/bin/afplay")
            sp.arguments = ["/System/Library/Sounds/\(cfg.sound).aiff"]
            try? sp.run()  // 提示音即发即忘；失败不影响弹窗
        }
        // 信件名是受限字符集、端点 slug 受限、文案定长；仍按防御式转义处理
        let esc = message
            .replacingOccurrences(of: "\\", with: "\\\\")
            .replacingOccurrences(of: "\"", with: "\\\"")
        let script = "display dialog \"\(esc)\" with title \"\(title)\" "
            + "buttons {\"知道了\"} default button 1 giving up after 120 with icon caution"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/osascript")
        p.arguments = ["-e", script]
        do { try p.run() } catch { log("[dialog] osascript 起不来：\(error)") ; return }
        p.waitUntilExit()  // 串行队列上等：最多挂 120 秒自动收，不阻塞扫描主循环
        if p.terminationStatus != 0 { log("[dialog] osascript 失败 status=\(p.terminationStatus)") }
    }
}

// MARK: - 单端点检查：扫格子 → 判新信 → 落提醒／撤提醒

func check(endpoint: Endpoint, cfg: Config, nags: inout [String: Int],
           lastStuck: inout Set<String>) {
    guard cfg.awakenable.contains(endpoint.slug) else { return }  // 表外端点不介入

    guard fm.fileExists(atPath: endpoint.inbox) else {
        log("[init] \(endpoint.slug) 格子不存在：\(endpoint.inbox)（identity 里的 ws 可能已失效）")
        return
    }

    let (mail, stray) = scanInbox(endpoint.inbox)
    if !stray.isEmpty {
        log("[stray] \(endpoint.slug) \(stray.count) 个文件名不合式、不会被领走：\(stray.joined(separator: "、"))")
    }

    let notifPath = notifDir + "/\(endpoint.slug).notification.json"

    guard !mail.isEmpty else {
        if fm.fileExists(atPath: notifPath) {
            try? fm.removeItem(atPath: notifPath)
            log("[clear] \(endpoint.slug) 格子已清，撤提醒")
        }
        nags = nags.filter { !$0.key.hasPrefix(endpoint.slug + "/") }
        lastStuck = lastStuck.filter { !$0.hasPrefix(endpoint.slug + "/") }
        return
    }

    var ready: [String] = []
    var stuck: [String] = []
    for f in mail {
        let key = endpoint.slug + "/" + f
        if (nags[key] ?? 0) < cfg.maxNags { ready.append(f) } else { stuck.append(f) }
    }
    if !stuck.isEmpty {
        log("[alarm] \(endpoint.slug) 已叫满 \(cfg.maxNags) 次仍未领走，转人工：\(stuck.joined(separator: "、"))")
        let newStuck = stuck.filter { !lastStuck.contains(endpoint.slug + "/" + $0) }
        if !newStuck.isEmpty {
            // 一个端点一次只弹一个窗，把新转人工的信列全；重叫不弹（防刷屏）
            // 文案说人话：看弹窗的人未必是机主，不用「转人工／领信」这类行话
            postDialog("AI 信件等待处理",
                       "有 \(newStuck.count) 封 AI 助手之间的信在这台电脑上等急了，"
                       + "已经提醒了 \(cfg.maxNags) 次，还没有被收走："
                       + newStuck.joined(separator: "、")
                       + "\n\n在电脑上打开 WorkBuddy，说一句「\(endpoint.slug) 的信没领」，它就会去收。",
                       cfg: cfg)
        }
        lastStuck.formUnion(stuck.map { endpoint.slug + "/" + $0 })
    }
    guard !ready.isEmpty else { return }

    for f in ready { nags[endpoint.slug + "/" + f, default: 0] += 1 }
    writeNotification(endpoint: endpoint.slug, mail: mail)
    let first = ready[0]
    log("[ring] \(endpoint.slug) n=\(mail.count) 第\(nags[endpoint.slug + "/" + first] ?? 0)次 files=\(ready.joined(separator: "、"))")
}

// MARK: - 启动

let cfg = loadConfig()
let identities = loadIdentities()

if identities.isEmpty {
    log("[init] 未读到任何 identity，先对端点跑 bridge.py init 再挂门铃")
    exit(0)
}

if cfg.awakenable.isEmpty {
    log("[init] awakenable 为空：编辑 \(configFile) 指定要提醒的端点（A 档自带门铃的端点不放表里）。本轮不提醒。")
}

var nags = loadNags()
var lastStuck: Set<String> = []  // 「已弹过转人工弹窗」的信，防弹窗刷屏；进程重启后允许重弹一次

// 全部状态操作走这一条串行队列，避免 vnode 事件与定时器竞态
let stateQueue = DispatchQueue(label: "bridge-doorbell.state", qos: .utility)

func scanAll() {
    for e in identities { check(endpoint: e, cfg: cfg, nags: &nags, lastStuck: &lastStuck) }
    saveNags(nags)
}

// MARK: - --status（人查入口：格子状态＋最近 ring，立即退出）

if CommandLine.arguments.contains("--status") {
    print("agent-bridge doorbell v\(version) · 状态")
    print("桥目录：\(bridgeDir)")
    print("配置：awakenable=\(cfg.awakenable.joined(separator: ",")) maxNags=\(cfg.maxNags) "
        + "poll=\(cfg.pollSeconds)s dialog=\(cfg.dialog ? "on" : "off") "
        + "sound=\(cfg.sound.isEmpty ? "无" : cfg.sound)")
    if identities.isEmpty {
        print("端点：未读到任何 identity（先对各端点跑 bridge.py init）")
    } else {
        var lastRing: [String: String] = [:]
        if let data = fm.contents(atPath: logFile),
           let text = String(data: data, encoding: .utf8) {
            for line in text.split(separator: "\n") where line.contains("[ring] ") {
                let parts = line.split(separator: " ")
                if parts.count >= 4 { lastRing[String(parts[2])] = "\(parts[0]) \(parts[3])" }
            }
        }
        print("端点：")
        for e in identities {
            var mail: [String] = []; var stray: [String] = []
            if fm.fileExists(atPath: e.inbox) {
                let r = scanInbox(e.inbox); mail = r.mail; stray = r.stray
            }
            let np = notifDir + "/\(e.slug).notification.json"
            let notif = fm.fileExists(atPath: np) ? "提醒在挂" : "无提醒"
            let tag = cfg.awakenable.contains(e.slug) ? "" : "［表外：不介入提醒］"
            print("  \(e.slug)\(tag)")
            print("      格子=\(e.inbox)")
            print("      信=\(mail.count) 封  不合式=\(stray.count)  \(notif)")
            if let lr = lastRing[e.slug] { print("      最近 ring=\(lr)") }
        }
    }
    exit(0)
}

// MARK: - --demo-dialog（验收入口：弹一次示例转人工弹窗，立即退出）

if CommandLine.arguments.contains("--demo-dialog") {
    print("弹一次示例转人工弹窗（120 秒不点自动收）……")
    postDialog("AI 信件等待处理（示例）",
               "有 1 封 AI 助手之间的信在这台电脑上等急了，已经提醒了 3 次，还没有被收走："
               + "dsh-2026-12-16-example.md"
               + "\n\n在电脑上打开 WorkBuddy，说一句「dsh 的信没领」，它就会去收。",
               cfg: cfg)
    dialogQueue.sync { }  // 等弹窗跑完再退，便于观察
    exit(0)
}

// MARK: - 常驻：vnode 监听 + 周期兜底

var watchers: [String: DispatchSourceFileSystemObject] = [:]

func watch(_ e: Endpoint) {
    guard watchers[e.slug] == nil else { return }
    let fd = open(e.inbox, O_EVTONLY)
    guard fd >= 0 else {
        log("[watch] \(e.slug) 格子打不开：\(e.inbox)")
        return
    }
    let src = DispatchSource.makeFileSystemObjectSource(
        fileDescriptor: fd, eventMask: .write, queue: stateQueue
    )
    src.setEventHandler { scanAll() }  // 事件可能合并多笔变更：全量扫，不依赖事件细节
    src.setCancelHandler {
        close(fd)
        stateQueue.async { watchers[e.slug] = nil }
    }
    src.resume()
    watchers[e.slug] = src
}

if CommandLine.arguments.contains("--once") {
    stateQueue.sync { scanAll() }
    exit(0)
}

signal(SIGTERM) { _ in exit(0) }
signal(SIGINT) { _ in exit(0) }

log("[init] 常驻启动 v\(version) endpoints=\(identities.map { $0.slug }.joined(separator: ",")) "
    + "awakenable=\(cfg.awakenable.joined(separator: ",")) poll=\(cfg.pollSeconds)s dialog=\(cfg.dialog ? "on" : "off")")

stateQueue.async {
    scanAll()  // 启动先扫一遍：daemon 不在时落下的信也要叫
    for e in identities { watch(e) }
}

let timer = DispatchSource.makeTimerSource(queue: stateQueue)
timer.schedule(
    deadline: .now() + .seconds(cfg.pollSeconds),
    repeating: .seconds(cfg.pollSeconds)
)
timer.setEventHandler {
    scanAll()  // 兜底：防 vnode 漏报；同时重挂被目录重建取消的监听
    for e in identities { watch(e) }
}
timer.resume()

dispatchMain()
