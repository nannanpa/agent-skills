// agent-bridge 门铃插件 · 浏览器半侧
// 在插件页的“行配置”里放一个「自动叫醒」开关：
//   开 = 有新信自动叫醒本端会话（mode: active）；
//   关 = 人工提醒模式，不自动叫醒，只写日志（mode: observe）。
// 保存走插件页宿主提供的 ConfigPageForm；mode 是 Host Config 的 volatile 字段，拨动即生效、不重载插件。
window.__ModuleLoader__.load({
  id: '@local/agent-bridge-doorbell-dsh',
  factory(require) {
    const React = require('react');
    const h = React.createElement;
    const NS = 'agent-bridge-doorbell-dsh';

    const zh = {
      summaryOn: '自动叫醒：开（有新信自动叫醒）',
      summaryOff: '自动叫醒：关（只监听记日志，不叫醒）',
      summaryUnknown: '自动叫醒',
      switchLabel: '自动叫醒',
      currentOn: '当前：开（active）',
      currentOff: '当前：关（observe）',
      purpose: '三种状态：自动叫醒开＝本端收件箱有新信时自动叫醒本端会话；自动叫醒关＝只监听并记日志，不自动叫醒、不弹窗或通知；总开关停用＝监听、日志、叫醒全停。',
      masterHint: '总开关在插件页（整包停用或本行停用），本页不显示；停用后连监听一起停。',
      loading: '正在读取当前开关…',
      unavailable: '当前环境不能编辑这个开关。',
      saving: '正在保存…',
      saved: '已保存',
      saveFailed: '保存失败：配置没有改变，请重试。',
    };
    const en = {
      summaryOn: 'Auto-wake: on (new mail wakes the session)',
      summaryOff: 'Auto-wake: off (listen and log only; no wake)',
      summaryUnknown: 'Auto-wake',
      switchLabel: 'Auto-wake',
      currentOn: 'Current: on (active)',
      currentOff: 'Current: off (observe)',
      purpose: 'Three states: Auto-wake on = new mail in this endpoint\'s inbox wakes this endpoint\'s session automatically; Auto-wake off = listen and log only, no automatic wake, popup or notification; master switch off = listening, logging and waking all stop.',
      masterHint: 'The master switch is on the Plugins page (disable the bundle or this row) and is not shown on this page; disabling it stops listening as well.',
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
.abdb-hint { margin: 0; color: var(--dsw-alias-label-secondary); font-size: 12px; line-height: 1.65; }
.abdb-status { min-height: 18px; font-size: 12px; color: var(--dsw-alias-label-secondary); }
.abdb-status[data-tone='error'] { color: var(--dsw-alias-state-error-primary); }
.abdb-status[data-tone='success'] { color: var(--dsw-alias-state-success-primary); }
`;

    function DoorbellSwitch(props) {
      const t = props.t;
      const form = props.form;
      const uid = React.useId();
      const labelId = uid + '-label';
      const purposeId = uid + '-purpose';
      const masterId = uid + '-master';
      const [pending, setPending] = React.useState(null);
      const [error, setError] = React.useState('');
      const [saved, setSaved] = React.useState(false);

      const snapshot = form && form.state;
      const status = snapshot && snapshot.status;
      const value = snapshot && snapshot.value;
      const mode = value && value.mode === 'active' ? 'active' : 'observe';
      const displayMode = pending || mode;
      const on = displayMode === 'active';
      const ready = status === 'ready';
      const writable = Boolean(snapshot && snapshot.writable);
      const busy = pending !== null;
      const canToggle = Boolean(form) && ready && writable && !busy;

      React.useEffect(() => {
        if (pending !== null && mode === pending) setPending(null);
      }, [pending, mode]);

      React.useEffect(() => {
        if (!saved) return undefined;
        const timer = setTimeout(() => setSaved(false), 2000);
        return () => clearTimeout(timer);
      }, [saved]);

      if (props.view === 'summary') {
        if (!form || !ready) return t('summaryUnknown');
        return t(mode === 'active' ? 'summaryOn' : 'summaryOff');
      }

      if (!form || !ready) {
        const message = !form || status === 'unavailable' ? t('unavailable') : t('loading');
        return h('div', { className: 'abdb-root' },
          h('style', null, CSS),
          h('p', { className: 'abdb-hint' }, message),
        );
      }

      const toggle = async () => {
        if (!canToggle) return;
        const next = on ? 'observe' : 'active';
        setError('');
        setSaved(false);
        setPending(next);
        try {
          const ok = await form.mutate([{ op: 'set', path: ['mode'], value: next }]);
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
            'aria-describedby': purposeId + ' ' + masterId,
            title: !writable ? t('unavailable') : undefined,
            disabled: !canToggle,
            onClick: toggle,
          }, h('span', { className: 'abdb-thumb' })),
        ]),
        h('p', { className: 'abdb-hint', id: purposeId, key: 'purpose' }, t('purpose')),
        h('p', { className: 'abdb-hint', id: masterId, key: 'master' }, t('masterHint')),
        h('div', {
          className: 'abdb-status',
          'data-tone': tone,
          key: 'status',
          role: 'status',
        }, statusText),
      ]);
    }

    return {
      inject: ['slots', 'locale'],
      apply(ctx) {
        ctx.effect(() => ctx.locale.register(NS, { zh, en }), 'agent-bridge-doorbell-dsh: dictionaries');
        ctx.slots.inject('plugins.row.config', () => ctx.slots.register({
          name: 'plugins.row.config',
          key: '@local/agent-bridge-doorbell-dsh#agent-bridge-doorbell-dsh',
          locale: NS,
        }, DoorbellSwitch));
      },
    };
  },
});
