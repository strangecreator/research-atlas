window.__ModuleLoader__.load({
  id: 'dsh-research-atlas',
  factory(require) {
    const { createElement: h } = require('react')
    const id = 'dsh-research-atlas'
    const kind = 'research-atlas'

    function Panel({ atlasSession }) {
      return h('iframe', {
        src: 'http://127.0.0.1:8765/?panel=1&session=' + encodeURIComponent('dsh-' + atlasSession),
        title: 'Research Atlas',
        style: { background: '#fff', display: 'block', width: '100%', height: '100%', border: 0 },
        allow: 'clipboard-write',
      })
    }

    function Button({ openAtlas }) {
      return h('button', {
        type: 'button', title: 'Open Research Atlas', onClick: openAtlas,
        style: {
          display: 'inline-flex', alignItems: 'center', gap: 6, cursor: 'pointer', border: 0,
          background: 'transparent', borderRadius: 8, padding: '4px 8px', color: 'inherit', font: 'inherit', fontWeight: 500,
        },
      }, h('svg', { width: 18, height: 18, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.65 },
        h('path', { d: 'M3 4h5a4 4 0 0 1 4 4v13a4 4 0 0 0-4-4H3zM21 4h-5a4 4 0 0 0-4 4v13a4 4 0 0 1 4-4h5z' }),
      ), 'Atlas')
    }

    function apply(ctx) {
      ctx.effect(() => ctx.sidebarRightTabs.register({
        id, kind, title: () => 'Atlas',
        guide: [{ id: 'reader', order: 10, title: () => 'Research Atlas', description: () => 'Read papers, tables and verified claims' }],
      }), 'atlas.tab')

      ctx.effect(() => ctx.slots.inject('sidebar.right.pane.tab', () => ctx.slots.register({
        name: 'sidebar.right.pane.tab', key: id, inject: sessionId => ({ atlasSession: sessionId }),
      }, Panel)), 'atlas.reader')

      ctx.effect(() => ctx.slots.inject('conversation.session.header.utilities', () => ctx.slots.register({
        name: 'conversation.session.header.utilities', id, order: 20,
        inject: sessionId => ({ openAtlas: () => ctx.sidebarRight.openTabIn(sessionId, kind) }),
      }, Button)), 'atlas.button')
    }

    return { name: id, inject: ['slots', 'sidebarRight', 'sidebarRightTabs'], apply }
  },
})
