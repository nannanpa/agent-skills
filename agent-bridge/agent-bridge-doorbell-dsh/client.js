// agent-bridge 门铃插件 · 浏览器半侧（v0.5.0）
// 开关挪到「插件详情页第一眼」：plugins.bundle.config（包详情页里，描述之后、行列表之前）。
// 为什么不是宿主行开关：DSH 的行开关是 RowSwitch → setRowEnabled(row.entryId, enabled)，
//   操作的是 loader 的 row.enabled（是否加载这一行），**不能绑 volatile Config**。
//   所以按预案：client 自绘「自动叫醒」，写 Config.mode（volatile），拨动即生效、不重载。
// 语义：开＝active（有新信自动叫醒）；关＝observe（只监听、记日志，不叫醒）；外层插件总开关停用＝全停。
window.__ModuleLoader__.load({
  id: 'agent-bridge-doorbell-dsh',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const NS = 'agent-bridge-doorbell-dsh';
    const ROW_ID = 'agent-bridge-doorbell-dsh'; // Host 插件 row 的 entry id＝Config namespace
    const BUNDLE = 'agent-bridge-doorbell-dsh';

    const zh = {
      summaryOn: '自动叫醒：开（active）',
      summaryOff: '自动叫醒：关（observe）',
      summaryUnknown: '自动叫醒',
      switchLabel: '自动叫醒',
      currentOn: '当前：开（active）',
      currentOff: '当前：关（observe）',
      loading: '正在读取当前开关…',
      unavailable: '当前环境不能编辑这个开关。',
      saving: '正在保存…',
      saved: '已保存',
      saveFailed: '保存失败：配置没有改变，请重试。',
    };
    const en = {
      summaryOn: 'Auto-wake: on (active)',
      summaryOff: 'Auto-wake: off (observe)',
      summaryUnknown: 'Auto-wake',
      switchLabel: 'Auto-wake',
      currentOn: 'Current: on (active)',
      currentOff: 'Current: off (observe)',
      loading: 'Loading the current switch…',
      unavailable: 'The switch cannot be edited in this environment.',
      saving: 'Saving…',
      saved: 'Saved',
      saveFailed: 'Save failed: the setting did not change. Try again.',
    };

    const CSS = `
.abdb-root { display: flex; flex-direction: column; gap: 14px; color: var(--dsw-alias-label-primary); font-size: 13px; line-height: 1.5; }
.abdb-card { display: flex; align-items: center; justify-content: space-between; gap: 16px; padding: 14px 16px; border: 1px solid var(--dsw-alias-border-l1); border-radius: var(--dsw-radius-lg); background: var(--dsw-alias-bg-layer-1); }
.abdb-copy { min-width: 0; display: flex; flex-direction: column; gap: 4px; }
.abdb-label { font-size: 14px; font-weight: 600; }
.abdb-current { color: var(--dsw-alias-label-secondary); font-size: 12px; }
.abdb-switch { box-sizing: border-box; position: relative; flex: 0 0 auto; width: 36px; height: 20px; padding: 2px; border: 0; border-radius: 999px; corner-shape: round; background: var(--dsw-alias-border-l3); cursor: pointer; }
.abdb-switch[aria-checked='true'] { background: var(--dsw-alias-brand-primary); }
.abdb-switch:disabled { cursor: default; opacity: 0.5; }
.abdb-switch:focus-visible { outline: var(--dsw-focus-ring-width) solid var(--dsw-focus-ring-color, var(--dsw-alias-state-business-primary)); outline-offset: 2px; }
.abdb-thumb { display: block; width: 16px; height: 16px; border-radius: 50%; corner-shape: round; background: var(--dsw-alias-label-primary-foreground); transition: transform 120ms ease; }
.abdb-switch[aria-checked='false'] .abdb-thumb { background: var(--dsw-alias-switch-thumb); }
.abdb-switch[aria-checked='true'] .abdb-thumb { transform: translateX(16px); }
.abdb-status { min-height: 18px; font-size: 12px; color: var(--dsw-alias-label-secondary); }
.abdb-status[data-tone='error'] { color: var(--dsw-alias-state-error-primary); }
.abdb-status[data-tone='success'] { color: var(--dsw-alias-state-success-primary); }
`;

    function DoorbellSwitch(props) {
      const t = props.t;
      const configForm = props.configForm;
      const uid = React.useId();
      const labelId = uid + '-label';
      const [pending, setPending] = React.useState(null);
      const [error, setError] = React.useState('');
      const [saved, setSaved] = React.useState(false);

      const subscribe = React.useCallback((cb) => configForm.subscribe(cb), [configForm]);
      const getSnapshot = React.useCallback(() => configForm.getSnapshot(), [configForm]);
      const snapshot = React.useSyncExternalStore(subscribe, getSnapshot);
      const status = snapshot && snapshot.status;
      const value = snapshot && snapshot.value;
      const mode = value && value.mode === 'active' ? 'active' : 'observe';
      const displayMode = pending || mode;
      const on = displayMode === 'active';
      const ready = status === 'ready';
      const writable = Boolean(snapshot && snapshot.writable);
      const busy = pending !== null;
      const canToggle = Boolean(configForm) && ready && writable && !busy;

      React.useEffect(() => {
        if (pending !== null && mode === pending) setPending(null);
      }, [pending, mode]);

      React.useEffect(() => {
        if (!saved) return undefined;
        const timer = setTimeout(() => setSaved(false), 2000);
        return () => clearTimeout(timer);
      }, [saved]);

      if (props.view === 'summary') {
        if (!ready) return t('summaryUnknown');
        return t(mode === 'active' ? 'summaryOn' : 'summaryOff');
      }

      if (!ready) {
        const message = status === 'unavailable' ? t('unavailable') : t('loading');
        return h('div', { className: 'abdb-root' },
          h('style', null, CSS),
          h('p', { className: 'abdb-status', role: 'status' }, message),
        );
      }

      const toggle = async () => {
        if (!canToggle) return;
        const next = on ? 'observe' : 'active';
        setError('');
        setSaved(false);
        setPending(next);
        try {
          const ok = await configForm.set('mode', next);
          if (ok) setSaved(true);
          else {
            setPending(null);
            setError(t('saveFailed'));
          }
        } catch {
          setPending(null);
          setError(t('saveFailed'));
        }
      };

      let statusText = '';
      let tone;
      if (error) {
        statusText = error;
        tone = 'error';
      } else if (busy) {
        statusText = t('saving');
      } else if (saved) {
        statusText = t('saved');
        tone = 'success';
      } else if (!writable) {
        statusText = t('unavailable');
      }

      return h('div', { className: 'abdb-root' }, [
        h('style', { key: 'style' }, CSS),
        h('div', { className: 'abdb-card', key: 'card' }, [
          h('div', { className: 'abdb-copy', key: 'copy' }, [
            h('div', { className: 'abdb-label', id: labelId, key: 'label' }, t('switchLabel')),
            h('div', { className: 'abdb-current', key: 'current' }, t(on ? 'currentOn' : 'currentOff')),
          ]),
          h('button', {
            key: 'switch',
            type: 'button',
            className: 'abdb-switch',
            role: 'switch',
            'aria-checked': on,
            'aria-labelledby': labelId,
            title: !writable ? t('unavailable') : undefined,
            disabled: !canToggle,
            onClick: toggle,
          }, h('span', { className: 'abdb-thumb' })),
        ]),
        h('div', { className: 'abdb-status', 'data-tone': tone, key: 'status', role: 'status' }, statusText),
      ]);
    }

    return {
      inject: ['slots', 'locale', 'configForms'],
      apply(ctx) {
        ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'agent-bridge-doorbell-dsh: dictionaries');
        // Host 的 row switch 只能 row.enabled；这里是 client 自绘（读/写 Config.mode）。
        const configForm = ctx.configForms.get(ROW_ID);
        ctx.slots.inject('plugins.bundle.config', () => ctx.slots.register({
          name: 'plugins.bundle.config',
          key: BUNDLE,
          locale: NS,
        }, (props) => h(DoorbellSwitch, { ...props, configForm })));
      },
    };
  },
});
