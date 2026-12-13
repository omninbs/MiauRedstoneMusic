/* MiauRedstoneMusic · 网页工作台交互层 */
(function () {
  'use strict';

  const tokenMeta = document.querySelector('meta[name="miau-token"]');
  const TOKEN = tokenMeta ? tokenMeta.content : '';

  const STEPS = [
    { n: 1, name: '歌曲', sub: '载入 .nbs' },
    { n: 2, name: '音轨', sub: '分组与主音轨' },
    { n: 3, name: '排版', sub: '形态与布局' },
    {
      n: 4, name: '特效', sub: '歌词 · 粒子（可选）',
      children: [
        { key: 'lyrics', name: '歌词字幕' },
        { key: 'lyrics-range', name: '歌词范围' },
        { key: 'particles', name: '粒子特效' },
      ],
    },
    { n: 5, name: '方块', sub: '自定义材质' },
    { n: 6, name: '预览', sub: '3D 检查' },
    { n: 7, name: '导出', sub: '.schem' },
  ];

  const app = {
    state: null,
    step: 1,
    effect: 'lyrics',
    preview: null,
    previewViewer: null,
    editorViewer: null,
    editor2d: null,
    layout2d: null,
    layoutMarkers: null,
    layoutLocked: false,
    layoutTimer: 0,
    editorMode: '3d',
    editorTarget: 'tracks',
    lyricDrag: null,
    lyricsPatchTimer: 0,
    selectedVid: null,
    previewToken: 0,
    dirty: true,
    selftest: null,
    selftestToken: 0,
    selftestKey: '',
    selftestTimer: 0,
    generated: null,
    textureCache: new Map(),
    infoCache: new Map(),
    patchTimer: 0,
    offsetTimer: 0,
  };

  const $ = (selector, root) => (root || document).querySelector(selector);
  const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

  // ── 基础请求 ─────────────────────────────────────────────
  async function api(path, options) {
    const opts = options || {};
    const init = {
      method: opts.body ? 'POST' : 'GET',
      headers: { 'X-Miau-Token': TOKEN },
      cache: 'no-store',
    };
    if (opts.body) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let response;
    try {
      response = await fetch(path, init);
    } catch (err) {
      throw new Error('无法连接本地服务，请确认启动窗口仍然开着');
    }
    let data;
    try {
      data = await response.json();
    } catch (err) {
      throw new Error('服务返回了无法解析的内容');
    }
    if (!data.ok) throw new Error(data.error || '请求失败');
    return data;
  }

  function toast(message, kind) {
    const host = $('#toasts');
    const item = document.createElement('div');
    item.className = 'toast' + (kind ? ' is-' + kind : ' is-info');
    item.textContent = message;
    host.appendChild(item);
    setTimeout(() => {
      item.style.transition = 'opacity .25s ease, transform .25s ease';
      item.style.opacity = '0';
      item.style.transform = 'translateY(6px)';
      setTimeout(() => item.remove(), 280);
    }, kind === 'error' ? 5200 : 2800);
  }

  function debounce(fn, delay) {
    let timer = 0;
    return function () {
      const args = arguments;
      clearTimeout(timer);
      timer = setTimeout(() => fn.apply(null, args), delay);
    };
  }

  async function textureSrc(block) {
    if (app.textureCache.has(block)) return app.textureCache.get(block);
    const response = await fetch('/api/texture?block=' + encodeURIComponent(block), {
      headers: { 'X-Miau-Token': TOKEN },
    });
    if (!response.ok) throw new Error('texture');
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    app.textureCache.set(block, url);
    return url;
  }

  function applyTexture(image, block) {
    if (!image) return;
    textureSrc(block).then((url) => { image.src = url; }).catch(() => {});
  }

  // ── 导航 ─────────────────────────────────────────────────
  function renderRail() {
    const list = $('#rail-list');
    list.innerHTML = STEPS.map((step) => {
      const sub = step.children ? (
        '<div class="rail-substeps">' + step.children.map((child) => (
          '<button class="rail-sub-btn" type="button" data-step="' + step.n +
          '" data-effect="' + child.key + '">' +
          '<span class="rail-sub-name">' + child.name + '</span>' +
          '<span class="rail-sub-tag">可选</span>' +
          '</button>'
        )).join('') + '</div>'
      ) : '';
      return '<li class="rail-item' + (step.children ? ' has-substeps' : '') + '">' +
        '<button class="rail-btn" type="button" data-step="' + step.n + '">' +
        '<span class="rail-num"><span>' + String(step.n).padStart(2, '0') + '</span></span>' +
        '<span class="rail-label"><span class="rail-name">' + step.name + '</span>' +
        '<span class="rail-sub">' + step.sub + '</span></span>' +
        '</button>' + sub + '</li>';
    }).join('');
    list.addEventListener('click', (event) => {
      const sub = event.target.closest('.rail-sub-btn');
      if (sub) {
        go(Number(sub.dataset.step), sub.dataset.effect);
        return;
      }
      const button = event.target.closest('.rail-btn');
      if (button) go(Number(button.dataset.step));
    });
  }

  function songLoaded() {
    return !!(app.state && app.state.song);
  }

  function go(n, effect) {
    if (typeof closePicker === 'function') closePicker();
    if (n > 1 && !songLoaded()) {
      toast('请先载入一首 NBS 歌曲', 'error');
      return;
    }
    app.step = n;
    $$('.step').forEach((panel) => {
      panel.classList.toggle('is-active', Number(panel.dataset.step) === n);
    });
    $$('.rail-btn').forEach((button) => {
      const value = Number(button.dataset.step);
      button.classList.toggle('is-active', value === n);
      button.classList.toggle('is-done', value < n && (value === 1 ? songLoaded() : true));
      button.disabled = value > 1 && !songLoaded();
    });
    $$('.rail-sub-btn').forEach((button) => {
      const same = Number(button.dataset.step) === n;
      button.classList.toggle('is-active', same && !!effect && button.dataset.effect === effect);
      button.classList.toggle('is-done', n > 4);
    });
    $('#rail-count').textContent = String(n).padStart(2, '0') + ' / ' + STEPS.length;
    $('#rail-bar').style.width = Math.round((n / STEPS.length) * 100) + '%';

    if (n === 6) {
      mountPreviewViewer();
      ensurePreview(false).then(() => {
        if (app.previewViewer) app.previewViewer.resize();
        if (app.editorViewer) app.editorViewer.resize();
        scheduleSelfTest();
      });
    }
    if (n === 3) mountLayout2D();
    if (n === 4) setEffect(effect || app.effect);
    if (n === 7) renderExportSummary();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  function setEffect(key) {
    const allowed = ['lyrics', 'lyrics-range', 'particles'];
    if (allowed.indexOf(key) < 0) key = 'lyrics';
    app.effect = key;
    $$('.effect-panel').forEach((panel) => {
      panel.hidden = panel.dataset.effectPanel !== key;
    });
    $$('#effect-tabs [data-effect]').forEach((button) => {
      const active = button.dataset.effect === key;
      button.classList.toggle('is-active', active);
      button.setAttribute('aria-selected', active ? 'true' : 'false');
    });
    $$('.rail-sub-btn').forEach((button) => {
      button.classList.toggle('is-active',
        Number(button.dataset.step) === 4 && button.dataset.effect === key);
    });
    if (key === 'lyrics-range') {
      ensurePreview(false).then(() => {
        if (app.editorViewer) app.editorViewer.resize();
      });
      mountEditor();
    }
    if (key === 'particles') renderParticles();
    window.scrollTo({ top: 0, behavior: 'smooth' });
  }

  document.addEventListener('click', (event) => {
    const goto = event.target.closest('[data-goto]');
    if (goto) go(Number(goto.dataset.goto));
  });

  // ── 状态渲染 ─────────────────────────────────────────────
  function applyState(state) {
    app.state = state;
    const song = state.song;
    const chipSong = $('#chip-song');

    if (song) {
      $('#chip-song-text').textContent = song.name + ' · ' + song.notes + ' 音符';
      chipSong.className = 'chip is-ok';
      $('#song-card').hidden = false;
      $('#song-empty').hidden = true;
      $('#song-name').textContent = song.name;
      $('#song-author').textContent = song.author;
      $('#song-path').value = song.path;
      $('#song-stats').innerHTML = [
        ['音符', String(song.notes)],
        ['原始音轨', String(song.layers)],
        ['分组', String(state.groups.length)],
        ['长度', song.seconds + ' 秒'],
      ].map((pair) => '<div><dt>' + pair[0] + '</dt><dd>' + pair[1] + '</dd></div>').join('');
      $('#preview-badge').textContent = song.maxTick + ' tick';
      const exportTicks = $('#export-ticks');
      if (exportTicks && document.activeElement !== exportTicks) {
        exportTicks.max = Math.max(1, song.maxTick);
        exportTicks.placeholder = String(song.maxTick);
      }
      $('#export-ticks-hint').textContent = 'tick（留空 = 全曲 ' + song.maxTick + '）';
    } else {
      $('#chip-song-text').textContent = '尚未载入歌曲';
      chipSong.className = 'chip chip-muted';
      $('#song-card').hidden = true;
      $('#song-empty').hidden = false;
    }

    renderTracks();
    renderStyles();
    renderParams();
    renderLyrics();
    renderParticles();
    renderBlocks();
    if (!app.generated) $('#output-path').value = $('#output-path').value || state.defaultOutput;
    if (song && app.preview) {
      // 配置变化后预览标记可能失效，保留旧画面直到重新加载
      $('#preview-warnings').innerHTML = '';
    }
    // 配置/分组变化后，旧的自动测试结果不再对应当前结构
    app.selftest = null;
    app.selftestKey = '';
    renderSelfTest();
    updateRailState();
  }

  function updateRailState() {
    $$('.rail-btn').forEach((button) => {
      const value = Number(button.dataset.step);
      button.disabled = value > 1 && !songLoaded();
      button.classList.toggle('is-active', value === app.step);
    });
    $$('.rail-sub-btn').forEach((button) => {
      button.disabled = !songLoaded();
      button.classList.toggle('is-active',
        Number(button.dataset.step) === app.step && button.dataset.effect === app.effect);
    });
  }

  // ── 音轨 ─────────────────────────────────────────────────
  function renderTracks() {
    const board = $('#group-board');
    if (!app.state || !app.state.song) {
      board.innerHTML = '';
      $('#track-summary').textContent = '载入歌曲后显示音轨。';
      $('#group-count').textContent = '0 组';
      return;
    }
    const tracks = app.state.tracks;
    const groups = app.state.groups;
    const byVid = new Map(tracks.map((track) => [track.vid, track]));

    if (app.selectedVid == null || !byVid.has(app.selectedVid)) {
      app.selectedVid = tracks.length ? tracks[0].vid : null;
    }
    const selected = app.selectedVid == null ? null : byVid.get(app.selectedVid);
    const masterGroup = app.state.config.master_group;

    board.innerHTML = groups.map((group) => {
      const members = group.vids.map((vid) => byVid.get(vid)).filter(Boolean);
      const chips = members.map((track) => (
        '<div class="track-chip' +
        (track.vid === app.selectedVid ? ' is-selected' : '') +
        (track.master ? ' is-master' : '') +
        '" role="button" tabindex="0" draggable="true" data-vid="' + track.vid + '">' +
        '<span class="track-chip-dot"></span>' +
        '<span class="track-chip-body">' +
        '<strong>' + escapeHtml(track.name) + '</strong>' +
        '<span>' + escapeHtml(track.category || '普通音轨') + ' · ' + track.notes + ' 音符</span>' +
        '</span>' +
        '<button class="chip-toggle' + (track.master ? ' is-on' : '') +
        '" type="button" data-chip-toggle="master" title="主音轨：音量模式下固定满音量">主</button>' +
        '<button class="chip-toggle is-stereo' + (track.stereo ? ' is-on' : '') +
        '" type="button" data-chip-toggle="stereo" title="立体声：复制成左右两条对称轨道">立体</button>' +
        '</div>'
      )).join('');

      const takeButton = selected && selected.group !== group.gid
        ? '<button class="group-take" type="button" data-take="' + group.gid + '">移入本组</button>'
        : '';
      const masterButton = '<button class="group-master' +
        (masterGroup === group.gid ? ' is-on' : '') +
        '" type="button" data-master-group="' + group.gid +
        '" title="设为核心组：普通排列里居中">★</button>';

      return '<section class="group-card' + (masterGroup === group.gid ? ' is-core' : '') +
        '" data-gid="' + group.gid + '">' +
        '<header class="group-head">' +
        '<span class="group-index">组 ' + (group.gid + 1) + '</span>' +
        '<span class="group-meta">' + members.length + ' 条 · ' + group.noteCount + ' 音符</span>' +
        masterButton + takeButton +
        '</header>' +
        '<div class="group-tracks">' + chips + '</div>' +
        '</section>';
    }).join('') +
      '<button class="group-new" id="group-new" type="button">' +
      '+ 新建分组</button>';

    $('#track-summary').textContent = tracks.length + ' 条虚拟音轨 · ' +
      groups.length + ' 个分组 · 同组共用一条红石轨道起点';
    $('#group-count').textContent = groups.length + ' 组';

    bindGroupBoard();
  }

  function bindGroupBoard() {
    $$('#group-board [data-vid]').forEach((chip) => {
      const vid = Number(chip.dataset.vid);
      chip.addEventListener('click', (event) => {
        if (event.target.closest('[data-chip-toggle]')) return;
        app.selectedVid = vid;
        renderTracks();
      });
      chip.addEventListener('keydown', (event) => {
        if (event.target.closest('[data-chip-toggle]')) return;
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          app.selectedVid = vid;
          renderTracks();
        }
      });
      chip.addEventListener('dragstart', (event) => {
        app.selectedVid = vid;
        event.dataTransfer.setData('text/plain', String(vid));
        event.dataTransfer.effectAllowed = 'move';
        chip.classList.add('is-dragging');
      });
      chip.addEventListener('dragend', () => chip.classList.remove('is-dragging'));
    });

    $$('#group-board [data-chip-toggle]').forEach((button) => {
      button.addEventListener('click', (event) => {
        event.stopPropagation();
        const vid = Number(button.closest('[data-vid]').dataset.vid);
        if (button.dataset.chipToggle === 'master') toggleMaster(vid);
        else toggleStereo(vid);
      });
    });

    $$('#group-board .group-card').forEach((card) => {
      const gid = Number(card.dataset.gid);
      card.addEventListener('dragover', (event) => {
        event.preventDefault();
        card.classList.add('is-over');
      });
      card.addEventListener('dragleave', () => card.classList.remove('is-over'));
      card.addEventListener('drop', (event) => {
        event.preventDefault();
        card.classList.remove('is-over');
        const vid = Number(event.dataTransfer.getData('text/plain'));
        if (!Number.isNaN(vid)) moveTrackToGroup(vid, gid);
      });
    });

    $$('#group-board [data-master-group]').forEach((button) => {
      button.addEventListener('click', (event) => {
        event.stopPropagation();
        setMasterGroup(Number(button.dataset.masterGroup));
      });
    });

    $$('#group-board [data-take]').forEach((button) => {
      button.addEventListener('click', (event) => {
        event.stopPropagation();
        if (app.selectedVid != null) moveTrackToGroup(app.selectedVid, Number(button.dataset.take));
      });
    });

    const newGroup = $('#group-new');
    if (newGroup) {
      newGroup.addEventListener('click', () => {
        if (app.selectedVid == null) return;
        const maxGid = Math.max(0, ...app.state.groups.map((group) => group.gid));
        moveTrackToGroup(app.selectedVid, maxGid + 1);
      });
      newGroup.addEventListener('dragover', (event) => {
        event.preventDefault();
        newGroup.classList.add('is-over');
      });
      newGroup.addEventListener('dragleave', () => newGroup.classList.remove('is-over'));
      newGroup.addEventListener('drop', (event) => {
        event.preventDefault();
        newGroup.classList.remove('is-over');
        const vid = Number(event.dataTransfer.getData('text/plain'));
        if (Number.isNaN(vid)) return;
        const maxGid = Math.max(0, ...app.state.groups.map((group) => group.gid));
        moveTrackToGroup(vid, maxGid + 1);
      });
    }
  }

  async function toggleMaster(vid) {
    const track = app.state.tracks.find((item) => item.vid === vid);
    if (!track) return;
    const ids = new Set(app.state.config.curve_master_layers || []);
    if (track.master) ids.delete(track.id); else ids.add(track.id);
    try {
      const data = await api('/api/config', {
        body: { patch: { curve_master_layers: Array.from(ids).sort((a, b) => a - b) } },
      });
      app.dirty = true;
      applyState(data.state);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function toggleStereo(vid) {
    const track = app.state.tracks.find((item) => item.vid === vid);
    if (!track) return;
    const ids = new Set(app.state.config.stereo_layers || []);
    if (track.stereo) ids.delete(track.id); else ids.add(track.id);
    try {
      const data = await api('/api/config', {
        body: { patch: { stereo_layers: Array.from(ids).sort((a, b) => a - b) } },
      });
      app.dirty = true;
      applyState(data.state);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function setMasterGroup(gid) {
    const current = app.state.config.master_group;
    const value = current === gid ? null : gid;
    try {
      const data = await api('/api/config', { body: { patch: { master_group: value } } });
      app.dirty = true;
      applyState(data.state);
      toast(value == null ? '已取消核心组' : ('组 ' + (gid + 1) + ' 设为核心组'), 'ok');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function moveTrackToGroup(vid, targetGid) {
    const groups = app.state.groups.map((group) => group.vids.slice());
    let moving = null;
    groups.forEach((vids) => {
      const index = vids.indexOf(vid);
      if (index >= 0) {
        vids.splice(index, 1);
        moving = vid;
      }
    });
    if (moving == null) return;
    const current = app.state.tracks.find((track) => track.vid === vid);
    if (current && current.group === targetGid) return;
    while (groups.length <= targetGid) groups.push([]);
    groups[targetGid].push(vid);
    const compact = groups.filter((vids) => vids.length);
    try {
      const data = await api('/api/groups', { body: { groups: compact } });
      app.selectedVid = vid;
      app.dirty = true;
      applyState(data.state);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  function escapeHtml(text) {
    return String(text == null ? '' : text)
      .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  // ── 排版 ─────────────────────────────────────────────────
  const STYLE_CATEGORY_ORDER = ['linear', 'ring', 'open', 'nest'];

  function renderStyleGroup(name, items, current) {
    return '<div class="style-group">' +
      '<span class="style-group-title">' + escapeHtml(name) + '</span>' +
      '<div class="style-group-grid">' + items.map((style) => (
        '<button class="style-card' + (style.id === current ? ' is-active' : '') +
        '" type="button" data-style="' + style.id + '">' +
        '<span class="style-top"><span class="style-name">' + style.name + '</span>' +
        '<span class="style-tag">' + style.tag + '</span></span>' +
        '<span class="style-desc">' + style.desc + '</span>' +
        '<svg class="style-check" viewBox="0 0 20 20" fill="none" stroke="currentColor" ' +
        'stroke-width="2" stroke-linecap="round"><path d="M4 10.5l4 4 8-9"/></svg>' +
        '</button>'
      )).join('') + '</div></div>';
  }

  function renderStyles() {
    const host = $('#style-sections');
    if (!app.state || !app.state.song) {
      if (host) host.innerHTML = '';
      return;
    }
    const styles = app.state.styles;
    const current = app.state.config.layout_style;
    const meta = styles.find((item) => item.id === current) || styles[0];
    const mode = meta && meta.mode === 'volume' ? 'volume' : 'normal';

    $$('#layout-mode [data-layout-mode]').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.layoutMode === mode);
    });
    const hint = $('#layout-mode-hint');
    if (hint) {
      hint.textContent = mode === 'volume'
        ? '盘曲型：按 NBS 力度决定音符盒离中心轴的距离，自动左右对称。'
        : '普通模式：先选形状，再在右侧网格里拖动各组轨道。';
    }

    let html = '';
    if (mode === 'volume') {
      html = renderStyleGroup('音量排版', styles.filter((s) => s.mode === 'volume'), current);
    } else {
      const normal = styles.filter((s) => s.mode !== 'volume');
      const cats = [];
      normal.forEach((style) => {
        const category = style.category || 'other';
        if (cats.indexOf(category) < 0) cats.push(category);
      });
      cats.sort((a, b) => {
        const ai = STYLE_CATEGORY_ORDER.indexOf(a);
        const bi = STYLE_CATEGORY_ORDER.indexOf(b);
        return (ai < 0 ? 99 : ai) - (bi < 0 ? 99 : bi);
      });
      html = cats.map((category) => {
        const items = normal.filter((s) => (s.category || 'other') === category);
        return renderStyleGroup(items[0].categoryName || '其他', items, current);
      }).join('');
    }
    if (host) host.innerHTML = html;

    $$('#style-sections [data-style]').forEach((card) => {
      card.addEventListener('click', () => {
        if (card.dataset.style === app.state.config.layout_style) return;
        patchConfig({ layout_style: card.dataset.style });
      });
    });
    updateLayoutEditorMode(mode);
  }

  function updateLayoutEditorMode(mode) {
    app.layoutLocked = mode === 'volume';
    const locked = $('#layout-locked');
    const wrap = $('#layout-canvas');
    if (locked) locked.hidden = !app.layoutLocked;
    if (wrap) wrap.classList.toggle('is-locked', app.layoutLocked);
    const reset = $('#layout-reset');
    if (reset) reset.disabled = app.layoutLocked;
    if (app.layout2d) app.layout2d.setLocked(app.layoutLocked);
    if (app.layoutLocked) {
      const list = $('#layout-list');
      if (list) list.innerHTML = '<p class="field-hint">音量模式下轨道位置由公式决定，切到普通模式即可手动摆放。</p>';
    }
  }

  // ── 2D 平面轨道布局 ──────────────────────────────────────
  function mountLayout2D() {
    if (!app.layout2d) {
      const canvas = $('#layout-canvas');
      if (!canvas) return;
      app.layout2d = new window.MiauLayout2D(canvas, {
        onSelect: (gid) => selectLayoutRow(gid),
        onMove: onLayoutMarkerMove,
      });
    }
    const meta = app.state && app.state.styles
      ? app.state.styles.find((item) => item.id === app.state.config.layout_style)
      : null;
    updateLayoutEditorMode(meta && meta.mode === 'volume' ? 'volume' : 'normal');
    app.layout2d.resize();
    refreshLayoutMarkers();
  }

  let layoutMarkersToken = 0;

  async function refreshLayoutMarkers() {
    if (!app.state || !app.state.song) return;
    const token = ++layoutMarkersToken;
    try {
      const data = await api('/api/markers');
      if (token !== layoutMarkersToken) return;
      app.layoutMarkers = data.markers;
      const editable = !!data.markers.editable;
      const list = $('#layout-list');
      if (list) {
        if (!editable) {
          list.innerHTML = '<p class="field-hint">' +
            escapeHtml(data.markers.reason || '当前排版不支持手动调整') + '</p>';
        } else {
          renderLayoutList();
        }
      }
      if (app.layout2d) {
        app.layout2d.setLocked(!editable);
        app.layout2d.setMarkers(data.markers.items || []);
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  function renderLayoutList() {
    const host = $('#layout-list');
    if (!host || !app.layoutMarkers || !app.layoutMarkers.editable) return;
    host.innerHTML =
      '<div class="layout-list-head"><span>分组</span><span>高度 Y</span><span>横向 Z</span></div>' +
      app.layoutMarkers.items.map((marker) => (
        '<div class="layout-row" data-gid="' + marker.gid + '">' +
        '<span class="layout-row-name"><span class="layout-dot"></span>' +
        '<span class="layout-row-label">' + escapeHtml(marker.label) +
        '<em>' + escapeHtml((marker.names || []).join(' / ') || ((marker.tracks || []).length + ' 条轨道')) +
        '</em></span></span>' +
        '<input class="marker-input" data-field="y" type="number" step="1" value="' + marker.y + '" />' +
        '<input class="marker-input" data-field="side" type="number" step="1" value="' + marker.side + '" />' +
        '</div>'
      )).join('');

    $$('#layout-list .layout-row').forEach((row) => {
      const gid = Number(row.dataset.gid);
      row.addEventListener('click', (event) => {
        if (event.target.tagName === 'INPUT') return;
        selectLayoutRow(gid);
      });
      $$('input', row).forEach((input) => {
        input.addEventListener('change', () => {
          const marker = (app.layoutMarkers.items || []).find((item) => item.gid === gid);
          if (!marker) return;
          const y = clampInt($('[data-field="y"]', row).value, -24, 96, marker.y);
          const side = clampInt($('[data-field="side"]', row).value, -128, 128, marker.side);
          applyLayoutMarker(gid, { y: y, side: side }, true);
        });
      });
    });
  }

  function selectLayoutRow(gid) {
    if (app.layout2d) app.layout2d.setSelected(gid);
    $$('#layout-list .layout-row').forEach((row) => {
      row.classList.toggle('is-selected', Number(row.dataset.gid) === gid);
    });
    const marker = app.layoutMarkers && (app.layoutMarkers.items || []).find((item) => item.gid === gid);
    if (marker) updateLayoutCoord(marker);
  }

  function updateLayoutCoord(marker) {
    const coord = $('#layout-coord');
    if (!coord) return;
    const z = marker.side > 0 ? '+' + marker.side : String(marker.side);
    coord.textContent = marker.label + ' · 中心轴 Z ' + z + ' · 高度 Y ' + marker.y;
  }

  function applyLayoutMarker(gid, position, final) {
    if (!app.layoutMarkers) return;
    const marker = (app.layoutMarkers.items || []).find((item) => item.gid === gid);
    if (!marker) return;
    marker.y = position.y;
    marker.side = position.side;
    marker.z = position.side;
    if (app.layout2d) app.layout2d.updateMarker(gid, position);
    const row = $('#layout-list .layout-row[data-gid="' + gid + '"]');
    if (row) {
      $('[data-field="y"]', row).value = position.y;
      $('[data-field="side"]', row).value = position.side;
      row.classList.add('is-selected');
    }
    updateLayoutCoord(marker);
    if (final) saveLayoutOffsets();
  }

  function onLayoutMarkerMove(gid, position, final) {
    applyLayoutMarker(gid, position, final);
  }

  const scheduleLayoutSave = debounce(() => saveLayoutOffsets(), 400);

  async function saveLayoutOffsets() {
    if (!app.layoutMarkers || !app.layoutMarkers.editable) return;
    const offsets = {};
    (app.layoutMarkers.items || []).forEach((marker) => {
      offsets[marker.gid] = { y: marker.y, side: marker.side };
    });
    try {
      await api('/api/offsets', { body: { offsets: offsets } });
      app.dirty = true;
      if (app.step === 6) schedulePreviewReload();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function resetLayoutOffsets() {
    try {
      const data = await api('/api/offsets/reset', { body: {} });
      app.dirty = true;
      applyState(data.state);
      if (app.step === 3) refreshLayoutMarkers();
      toast('轨道位置已恢复默认', 'ok');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  function renderParams() {
    const grid = $('#param-grid');
    if (!app.state || !app.state.song) {
      grid.innerHTML = '';
      $('#param-desc').textContent = '载入歌曲后可调整排版参数。';
      $('#param-style-name').textContent = '—';
      return;
    }
    const state = app.state;
    const style = state.config.layout_style;
    const meta = state.styles.find((item) => item.id === style);
    const keys = state.layoutParams[style] || [];
    $('#param-desc').textContent = meta ? meta.desc : '';
    $('#param-style-name').textContent = meta ? meta.name : style;
    $('#curve-notice').hidden = style !== 'curve';

    const html = [];
    keys.forEach((key) => {
      if (key === 'curve_minecart') {
        html.push(
          '<div class="param param-toggle"><div><span class="param-name">隐形矿车跟随</span>' +
          '<p>生成命令方块链，自动召唤、骑乘并逐 tick 传送。</p></div>' +
          '<label class="switch"><input type="checkbox" data-toggle="curve_minecart"' +
          (state.config.curve_minecart ? ' checked' : '') + ' /><span></span></label></div>');
        return;
      }
      if (key === 'curve_trim_silent') {
        html.push(
          '<div class="param param-toggle"><div><span class="param-name">实验性 · 静音裁剪</span>' +
          '<p>删除开头/中间/结尾超过阈值的空音轨段；开头与中间用线路桥在正确时刻唤醒。</p></div>' +
          '<label class="switch"><input type="checkbox" data-toggle="curve_trim_silent"' +
          (state.config.curve_trim_silent ? ' checked' : '') + ' /><span></span></label></div>');
        return;
      }
      if (key === 'curve_dual_track') {
        html.push(
          '<div class="param param-toggle"><div><span class="param-name">实验性 · 双轨音量</span>' +
          '<p>按音量公式算出直线距离；当高低音量的距离差超过 16 格（红石线 15 格 + 音符盒 1 格的物理极限）时，同侧外扩生成副音轨。</p></div>' +
          '<label class="switch"><input type="checkbox" data-toggle="curve_dual_track"' +
          (state.config.curve_dual_track ? ' checked' : '') + ' /><span></span></label></div>');
        return;
      }
      if (key === 'curve_command_side') {
        const sides = [['right', '右'], ['left', '左'], ['up', '上'], ['down', '下']];
        const options = sides.map(([value, name]) =>
          '<option value="' + value + '"' +
          (state.config.curve_command_side === value ? ' selected' : '') +
          '>' + name + '侧</option>');
        html.push(
          '<div class="param"><div class="param-head"><span class="param-name">命令方块链方位</span>' +
          '<span class="param-value">尽量在 48 格外</span></div>' +
          '<select class="input" data-select-text="curve_command_side">' +
          options.join('') + '</select></div>');
        return;
      }
      if (key === 'master_group') {
        return;
      }
      const spec = state.paramSpecs[key];
      if (!spec) return;
      const value = state.config[key];
      const step = spec.type === 'float' ? 0.1 : 1;
      html.push(
        '<div class="param"><div class="param-head">' +
        '<span class="param-name">' + spec.label + '</span>' +
        '<span class="param-value" id="pv-' + key + '">' + formatNumber(value, spec) + '</span>' +
        '</div><input type="range" data-param="' + key + '" min="' + spec.min +
        '" max="' + spec.max + '" step="' + step + '" value="' + value + '" /></div>');
    });
    grid.innerHTML = html.join('');

    $$('#param-grid [data-param]').forEach((input) => {
      const key = input.dataset.param;
      const spec = state.paramSpecs[key];
      input.addEventListener('input', () => {
        $('#pv-' + key).textContent = formatNumber(input.value, spec);
      });
      input.addEventListener('change', () => {
        const value = spec.type === 'float' ? Number(input.value) : parseInt(input.value, 10);
        patchConfig({ [key]: value });
      });
    });
    $$('#param-grid [data-toggle]').forEach((input) => {
      input.addEventListener('change', () => {
        patchConfig({ [input.dataset.toggle]: input.checked });
      });
    });
    $$('#param-grid [data-select]').forEach((select) => {
      select.addEventListener('change', () => {
        const value = select.value === '' ? null : Number(select.value);
        patchConfig({ [select.dataset.select]: value });
      });
    });
    $$('#param-grid [data-select-text]').forEach((select) => {
      select.addEventListener('change', () => {
        patchConfig({ [select.dataset.selectText]: select.value });
      });
    });
  }

  function formatNumber(value, spec) {
    const number = Number(value);
    const text = spec.type === 'float' ? (Math.round(number * 10) / 10).toString() : String(number);
    return spec.unit ? text + ' ' + spec.unit : text;
  }

  async function patchConfig(partial) {
    try {
      const data = await api('/api/config', { body: { patch: partial } });
      app.dirty = true;
      applyState(data.state);
      if (app.step === 3) refreshLayoutMarkers();
      if (app.step === 6 || (app.step === 4 && app.effect === 'lyrics-range')) {
        schedulePreviewReload();
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  const schedulePreviewReload = debounce(() => {
    if (app.step === 6 || (app.step === 4 && app.effect === 'lyrics-range')) ensurePreview(true);
  }, 700);

  const SCHEDULE_PRESETS = {
    light: { label: '轻', trail: 12, height: 2, linger: 20 },
    normal: { label: '中', trail: 24, height: 3, linger: 40 },
    strong: { label: '强', trail: 48, height: 5, linger: 60 },
  };
  const PARTICLE_CURVES = [['arc', '弧线'], ['sine', '正弦'], ['line', '直线']];

  // ── 粒子特效 ─────────────────────────────────────────────
  function renderParticles() {
    if (!app.state) return;
    const config = app.state.config;
    const tracks = app.state.tracks || [];
    const enabled = !!config.particles_enabled;
    const selected = new Set(config.particles_layers || []);

    const toggle = $('#particles-enabled');
    toggle.checked = enabled;
    $('#particles-body').classList.toggle('is-off', !enabled);
    const tabState = $('#tab-particles-state');
    if (tabState) {
      tabState.textContent = enabled ? '已开启' : '关闭';
      tabState.classList.toggle('is-on', enabled);
    }

    const layers = $('#particle-layers');
    layers.innerHTML = tracks.length
      ? tracks.map((track) => (
        '<button class="layer-pill' + (selected.has(track.vid) ? ' is-on' : '') +
        (enabled ? '' : ' is-disabled') + '" type="button" data-vid="' + track.vid + '">' +
        '<span class="layer-dot"></span>' + escapeHtml(track.name) +
        '<em>' + escapeHtml(track.category || '音轨') + '</em></button>'
      )).join('')
      : '<p class="field-hint">载入歌曲后可选择参与粒子的音轨。</p>';
    $$('#particle-layers [data-vid]').forEach((button) => {
      button.addEventListener('click', () => toggleParticleLayer(Number(button.dataset.vid)));
    });

    $$('#particle-presets [data-particle-preset]').forEach((button) => {
      const key = button.dataset.particlePreset;
      button.classList.toggle('is-active', key === config.particles_preset);
      button.disabled = !enabled;
    });

    const params = [
      ['particles_trail', '拖尾长度', 2, 256, 1, ''],
      ['particles_height', '跳动高度', 0.5, 64, 0.5, ' 格'],
      ['particles_linger', '末音符后停留', -1, 600, 1, ' tick'],
    ];
    $('#particle-params').innerHTML = params.map((item) => (
      '<div class="param"><div class="param-head">' +
      '<span class="param-name">' + item[1] + '</span>' +
      '<span class="param-value" id="pv-' + item[0] + '">' +
      formatNumber(config[item[0]], { type: item[4] < 1 ? 'float' : 'int', unit: item[5].trim() }) +
      '</span></div>' +
      '<input type="range" data-particle-param="' + item[0] + '" min="' + item[2] +
      '" max="' + item[3] + '" step="' + item[4] + '" value="' + config[item[0]] +
      '"' + (enabled ? '' : ' disabled') + ' /></div>' +
      (item[0] === 'particles_linger'
        ? '<div class="param param-select"><div class="param-head">' +
          '<span class="param-name">竖直起伏</span></div>' +
          '<select class="input" id="particle-curve"' + (enabled ? '' : ' disabled') + '>' +
          PARTICLE_CURVES.map((pair) => '<option value="' + pair[0] + '"' +
            (config.particles_curve === pair[0] ? ' selected' : '') + '>' + pair[1] +
            '</option>').join('') + '</select></div>'
        : '')
    )).join('');

    $$('#particle-params [data-particle-param]').forEach((input) => {
      const key = input.dataset.particleParam;
      const step = Number(input.step);
      input.addEventListener('input', () => {
        $('#pv-' + key).textContent = formatNumber(input.value, {
          type: step < 1 ? 'float' : 'int',
          unit: key === 'particles_height' ? '格'
            : key === 'particles_linger' ? 'tick' : '',
        });
      });
      input.addEventListener('change', () => {
        const value = step < 1 ? Number(input.value) : parseInt(input.value, 10);
        patchConfig({ [key]: value });
      });
    });
    const curve = $('#particle-curve');
    if (curve) {
      curve.addEventListener('change', () => patchConfig({ particles_curve: curve.value }));
    }

    const color = $('#particle-color');
    const gradient = $('#particle-gradient');
    color.disabled = !enabled;
    gradient.disabled = !enabled;
    if (document.activeElement !== color) color.value = config.particles_color || '';
    if (document.activeElement !== gradient) gradient.value = config.particles_gradient || '';
  }

  async function toggleParticleLayer(vid) {
    if (!app.state) return;
    const selected = new Set(app.state.config.particles_layers || []);
    if (selected.has(vid)) selected.delete(vid); else selected.add(vid);
    patchConfig({ particles_layers: Array.from(selected).sort((a, b) => a - b) });
  }

  function bindParticleControls() {
    $('#particles-enabled').addEventListener('change', (event) => {
      const on = event.target.checked;
      const patch = { particles_enabled: on };
      const current = app.state.config.particles_layers || [];
      if (on && !current.length && app.state.tracks.length) {
        patch.particles_layers = app.state.tracks.map((track) => track.vid);
      }
      patchConfig(patch);
    });

    $$('#particle-presets [data-particle-preset]').forEach((button) => {
      button.addEventListener('click', () => {
        const preset = SCHEDULE_PRESETS[button.dataset.particlePreset];
        if (!preset) return;
        patchConfig({
          particles_preset: button.dataset.particlePreset,
          particles_trail: preset.trail,
          particles_height: preset.height,
          particles_linger: preset.linger,
          particles_enabled: true,
        });
      });
    });

    [['#particle-color', 'particles_color'], ['#particle-gradient', 'particles_gradient']]
      .forEach((pair) => {
        const input = $(pair[0]);
        const commit = () => patchConfig({ [pair[1]]: input.value.trim() });
        input.addEventListener('change', commit);
        input.addEventListener('keydown', (event) => {
          if (event.key === 'Enter') commit();
        });
      });
  }

  // ── 歌词 ─────────────────────────────────────────────────
  const LYRIC_PARAMS = [
    ['lyrics_scale', '字号 scale', 1, 32, 0.5, ''],
    ['lyrics_enter', '每字入场', 0, 10, 1, ' tick'],
    ['lyrics_exit', '每字出场', 0, 10, 1, ' tick'],
    ['lyrics_start_lead_ticks', '相对音乐提前', 0, 20, 1, ' tick'],
    ['lyrics_char_threshold', '断句阈值', 0, 20, 1, ' tick'],
    ['lyrics_max_chars', '每句字数上限', 0, 40, 1, ' 字'],
    ['lyrics_y_offset', '文字高度', -16, 32, 1, ' 格'],
    ['lyrics_lead_distance', '保持距离', 0, 64, 1, ' 格'],
    ['lyrics_jitter_x', '位置随机 X', 0, 32, 0.5, ' 格'],
    ['lyrics_jitter_y', '位置随机 Y', 0, 32, 0.5, ' 格'],
    ['lyrics_jitter_z', '位置随机 Z', 0, 32, 0.5, ' 格'],
    ['lyrics_chain_y_offset', '命令方块层偏移', 1, 16, 1, ' 层'],
  ];

  const LYRIC_STYLE_LABELS = {
    up: '向上', down: '向下', left: '向左', right: '向右',
    shrink: '由大到正常', enlarge: '由小到正常',
    in: '拉近', out: '推远',
    horizontal: '水平翻转', vertical: '垂直翻转',
    roll: '翻滚', yaw: '偏航', pitch: '俯仰',
    drop: '下落', rise: '上升',
    clear: '变清晰', blur: '变模糊',
  };

  function fillLyricSelect(select, animations, current, noneLabel) {
    const options = ['<option value="">' + noneLabel + '</option>'];
    Object.keys(animations || {}).forEach((category) => {
      const items = (animations[category] || []).map((style) => {
        const value = category + ':' + style;
        return '<option value="' + value + '"' +
          (current === value ? ' selected' : '') + '>' +
          category + ' · ' + (LYRIC_STYLE_LABELS[style] || style) + '</option>';
      });
      if (items.length) {
        options.push('<optgroup label="' + category + '">' + items.join('') + '</optgroup>');
      }
    });
    select.innerHTML = options.join('');
    select.value = current || '';
  }

  function renderLyrics() {
    if (!app.state) return;
    const config = app.state.config;
    const info = app.state.lyrics || {};
    const imported = info.imported || 0;
    const valid = info.valid !== false;
    const enabled = config.lyrics_enabled !== false;

    const toggle = $('#lyrics-enabled');
    if (toggle) toggle.checked = enabled;

    const chip = $('#lyrics-chip');
    if (chip) {
      chip.className = 'chip ' + (imported
        ? (enabled ? (valid ? 'is-ok' : 'is-warn') : 'chip-muted')
        : 'chip-muted');
      $('#lyrics-chip-text').textContent = imported
        ? (enabled
          ? imported + ' 条 · ' + (info.sentences || 0) + ' 句'
          : '已关闭 · ' + imported + ' 条')
        : '未导入';
    }
    const tabState = $('#tab-lyrics-state');
    if (tabState) {
      tabState.textContent = imported ? (enabled ? '已启用' : '已关闭') : '未导入';
      tabState.classList.toggle('is-on', imported && enabled);
    }

    const status = $('#lyrics-status');
    if (status) {
      if (!imported) {
        status.innerHTML = '<span class="field-hint">尚未导入歌词。导入 JSON 后自动启用逐字粒子字幕。</span>';
      } else if (!enabled) {
        status.innerHTML = '<span class="field-hint">歌词功能已关闭；导出与预览都不会生成歌词命令方块。' +
          '打开右上角开关即可恢复。</span>';
      } else if (!valid) {
        status.innerHTML = '<div class="lyrics-problems"><strong>歌词数据不符合逐字模式：</strong>' +
          (info.problems || []).map((text) => '<span>' + escapeHtml(text) + '</span>').join('') +
          '</div>';
      } else {
        const first = info.firstTick == null ? 0 : info.firstTick;
        const last = info.lastTick == null ? 0 : info.lastTick;
        status.innerHTML = '<div class="lyrics-stats">' +
          '<span><strong>' + imported + '</strong> 条歌词</span>' +
          '<span><strong>' + (info.sentences || 0) + '</strong> 句</span>' +
          '<span><strong>' + (info.chars || 0) + '</strong> 字</span>' +
          '<span>tick ' + first + ' – ' + last + '</span>' +
          '</div>';
      }
    }

    const preview = $('#lyrics-preview');
    if (preview) {
      const segments = info.segments || [];
      preview.innerHTML = segments.map((segment) => (
        '<span class="lyrics-seg"><em>' + (segment.tick / 10).toFixed(1) + 's</em>' +
        escapeHtml(segment.text) + '</span>'
      )).join('');
      if (segments.length >= 120 && (info.sentences || 0) > 120) {
        preview.innerHTML += '<span class="lyrics-seg is-more">…另有 ' +
          ((info.sentences || 0) - 120) + ' 句</span>';
      }
    }

    const grid = $('#lyrics-params');
    if (grid) {
      grid.innerHTML = LYRIC_PARAMS.map((item) => {
        const key = item[0];
        const value = config[key];
        const step = item[4];
        const spec = { type: step < 1 ? 'float' : 'int', unit: item[5].trim() };
        const isJitter = key.indexOf('lyrics_jitter') === 0;
        const valueHtml = isJitter
          ? '<input class="param-number" type="number" data-lyric-number="' + key +
            '" min="' + item[2] + '" max="' + item[3] + '" step="' + step +
            '" value="' + value + '" />'
          : '<span class="param-value" id="pv-' + key + '">' + formatNumber(value, spec) + '</span>';
        return '<div class="param"><div class="param-head">' +
          '<span class="param-name">' + item[1] + '</span>' + valueHtml +
          '</div><input type="range" data-lyric-param="' + key + '" min="' + item[2] +
          '" max="' + item[3] + '" step="' + step + '" value="' + value + '" /></div>';
      }).join('');
      $$('#lyrics-params [data-lyric-param]').forEach((input) => {
        const key = input.dataset.lyricParam;
        const item = LYRIC_PARAMS.find((entry) => entry[0] === key);
        const step = Number(input.step);
        const spec = { type: step < 1 ? 'float' : 'int', unit: item ? item[5].trim() : '' };
        const number = $('[data-lyric-number="' + key + '"]', grid);
        input.addEventListener('input', () => {
          if (number) number.value = input.value;
          else $('#pv-' + key).textContent = formatNumber(input.value, spec);
        });
        input.addEventListener('change', () => {
          const value = step < 1 ? Number(input.value) : parseInt(input.value, 10);
          patchConfig({ [key]: value });
        });
        if (number) {
          number.addEventListener('input', () => {
            if (number.value !== '') input.value = number.value;
          });
          number.addEventListener('change', () => {
            let value = Number(number.value);
            if (!Number.isFinite(value)) value = Number(input.value);
            value = Math.max(Number(number.min), Math.min(Number(number.max), value));
            number.value = value;
            input.value = value;
            patchConfig({ [key]: value });
          });
        }
      });
    }

    const color = $('#lyrics-color');
    if (color && document.activeElement !== color) color.value = config.lyrics_color || '';
    const side = $('#lyrics-side-offset');
    if (side && document.activeElement !== side) {
      side.value = config.lyrics_side_offset == null ? '' : config.lyrics_side_offset;
    }
    const follow = $('#lyrics-follow');
    if (follow) follow.checked = config.lyrics_follow !== false;
    const punctuation = $('#lyrics-punctuation');
    if (punctuation) punctuation.checked = !!config.lyrics_break_on_punctuation;
    fillLyricSelect($('#lyrics-anim-in'), app.state.lyricsAnimations,
      config.lyrics_anim_in || '', '不使用动画');
    fillLyricSelect($('#lyrics-anim-out'), app.state.lyricsAnimations,
      config.lyrics_anim_out || '', '使用入场动画的镜像');
  }

  async function importLyrics() {
    const input = $('#lyrics-path');
    const path = input.value.trim();
    if (!path) {
      toast('请填写歌词 JSON 路径', 'error');
      return;
    }
    const button = $('#btn-import-lyrics');
    button.disabled = true;
    button.textContent = '导入中…';
    try {
      const data = await api('/api/lyrics', { body: { path: path } });
      app.dirty = true;
      applyState(data.state);
      const info = data.state.lyrics || {};
      toast('已导入 ' + (info.imported || 0) + ' 条歌词，断成 ' +
        (info.sentences || 0) + ' 句', 'ok');
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      button.disabled = false;
      button.textContent = '导入歌词';
    }
  }

  async function clearLyrics() {
    if (!(app.state.lyrics || {}).imported) {
      toast('当前没有歌词', 'info');
      return;
    }
    if (!window.confirm('确定清空已导入的歌词吗？')) return;
    try {
      const data = await api('/api/lyrics/clear', { body: {} });
      app.dirty = true;
      applyState(data.state);
      toast('已清空歌词', 'ok');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  function bindLyricsControls() {
    $('#lyrics-enabled').addEventListener('change', (event) => {
      patchConfig({ lyrics_enabled: event.target.checked });
    });
    $('#btn-import-lyrics').addEventListener('click', importLyrics);
    $('#btn-clear-lyrics').addEventListener('click', clearLyrics);
    const preset = $('#btn-lyrics-preset');
    if (preset) {
      preset.addEventListener('click', async () => {
        await patchConfig({
          lyrics_follow: true,
          lyrics_lead_distance: 16,
          lyrics_y_offset: 5,
          lyrics_side_offset: null,
          lyrics_jitter_x: 0,
          lyrics_jitter_y: 0,
          lyrics_jitter_z: 0,
          lyrics_scale: 10,
        });
        toast('已恢复推荐歌词参数：跟随音乐、随机范围 0', 'ok');
      });
    }
    $('#btn-pick-lyrics').addEventListener('click', () =>
      pickFile('lyrics', $('#lyrics-path'), false));
    $('#lyrics-path').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') importLyrics();
    });

    const color = $('#lyrics-color');
    const commitColor = () => patchConfig({ lyrics_color: color.value.trim() });
    color.addEventListener('change', commitColor);
    color.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') commitColor();
    });

    [['#lyrics-anim-in', 'lyrics_anim_in'], ['#lyrics-anim-out', 'lyrics_anim_out']]
      .forEach((pair) => {
        const select = $(pair[0]);
        select.addEventListener('change', () => patchConfig({ [pair[1]]: select.value }));
      });

    const side = $('#lyrics-side-offset');
    const commitSide = () => patchConfig({
      lyrics_side_offset: side.value === '' ? null : parseInt(side.value, 10),
    });
    side.addEventListener('change', commitSide);
    side.addEventListener('keydown', (event) => {
      if (event.key === 'Enter') commitSide();
    });

    $('#lyrics-follow').addEventListener('change',
      (event) => patchConfig({ lyrics_follow: event.target.checked }));
    $('#lyrics-punctuation').addEventListener('change',
      (event) => patchConfig({ lyrics_break_on_punctuation: event.target.checked }));
  }

  // ── 方块 ─────────────────────────────────────────────────
  const BLOCK_KEYS = {
    empty_block: {
      preview: '#preview-empty', status: 'empty',
      label: '空 tick 方块', fallback: '跟随空 tick 方块',
    },
    support_block: {
      preview: '#preview-support', status: 'support',
      label: '支撑方块', fallback: '跟随支撑方块',
    },
    lane_block_left: {
      preview: '#preview-lane-left', status: 'lane-left',
      label: '左音轨空音符方块', fallback: '跟随空 tick 方块',
    },
    lane_support_left: {
      preview: '#preview-support-left', status: 'support-left',
      label: '左音轨支撑方块', fallback: '跟随支撑方块',
    },
    lane_block_right: {
      preview: '#preview-lane-right', status: 'lane-right',
      label: '右音轨空音符方块', fallback: '跟随空 tick 方块',
    },
    lane_support_right: {
      preview: '#preview-support-right', status: 'support-right',
      label: '右音轨支撑方块', fallback: '跟随支撑方块',
    },
  };

  function blockDisplayName(block) {
    const gallery = (app.state && app.state.blockGallery) || [];
    for (let i = 0; i < gallery.length; i++) {
      const found = gallery[i].blocks.find((item) => item.id === block);
      if (found) return found.name;
    }
    return String(block).split(':').pop().replace(/_/g, ' ');
  }

  function renderBlocks() {
    if (!app.state) return;
    const config = app.state.config;
    const fallbackOf = (key) => (key.indexOf('support') >= 0
      ? config.support_block : config.empty_block);
    $$('[data-block-key]').forEach((trigger) => {
      const key = trigger.dataset.blockKey;
      const meta = BLOCK_KEYS[key] || {};
      const value = config[key] || '';
      const nameEl = $('[data-block-name]', trigger);
      const idEl = $('[data-block-id]', trigger);
      if (nameEl) nameEl.textContent = value ? blockDisplayName(value)
        : (meta.fallback || '跟随默认方块');
      if (idEl) idEl.textContent = value || '—';
      const icon = $('.block-trigger-icon img', trigger);
      if (icon) applyTexture(icon, value || fallbackOf(key));
    });
    Object.keys(BLOCK_KEYS).forEach((key) => {
      const meta = BLOCK_KEYS[key];
      const value = config[key] || '';
      setPickerPreview(meta.preview, value || fallbackOf(key));
      checkBlockInfo(meta.status, value);
    });
    const lamp = $('#toggle-master-lamp');
    if (lamp) lamp.checked = !!config.curve_master_lamp;
  }

  function setPickerPreview(selector, block) {
    const host = $(selector);
    if (!host) return;
    let image = $('img', host);
    if (!image) {
      host.innerHTML = '';
      image = document.createElement('img');
      image.alt = '';
      host.appendChild(image);
    }
    applyTexture(image, block);
  }

  // 浮层选择器：一次只打开一个，内容与图标彼此独立，避免互相串改
  const picker = { node: null, key: null, trigger: null, category: 'all', query: '' };

  function ensurePicker() {
    if (picker.node) return picker.node;
    const node = document.createElement('div');
    node.className = 'block-popover';
    node.setAttribute('role', 'dialog');
    node.setAttribute('aria-label', '选择方块');
    node.hidden = true;
    node.innerHTML =
      '<div class="bp-head">' +
        '<div class="bp-title"><span class="kicker">选择方块</span><strong data-bp-title>空 tick 方块</strong></div>' +
        '<label class="bp-search"><span aria-hidden="true">⌕</span>' +
        '<input type="search" placeholder="搜索名称或 ID" data-bp-search autocomplete="off" /></label>' +
        '<button class="bp-close" type="button" data-bp-close aria-label="关闭">×</button>' +
      '</div>' +
      '<div class="bp-body">' +
        '<nav class="bp-cats" data-bp-cats></nav>' +
        '<div class="bp-grid-wrap">' +
          '<div class="bp-grid" data-bp-grid></div>' +
          '<p class="bp-empty" data-bp-empty hidden>没有匹配的方块</p>' +
        '</div>' +
      '</div>' +
      '<div class="bp-foot">' +
        '<label class="bp-manual"><span>模组方块 ID</span>' +
        '<input class="input input-mono" type="text" spellcheck="false" placeholder="namespace:block_id" data-bp-input /></label>' +
        '<button class="btn btn-ghost btn-sm" type="button" data-bp-reset hidden>跟随空 tick 方块</button>' +
        '<button class="btn btn-primary btn-sm" type="button" data-bp-apply>应用</button>' +
      '</div>';
    document.body.appendChild(node);
    $('[data-bp-close]', node).addEventListener('click', closePicker);
    $('[data-bp-search]', node).addEventListener('input', (event) => {
      picker.query = event.target.value.trim().toLowerCase();
      renderPickerBody();
    });
    $('[data-bp-cats]', node).addEventListener('click', (event) => {
      const chip = event.target.closest('[data-cat]');
      if (!chip) return;
      picker.category = chip.dataset.cat;
      renderPickerBody();
    });
    $('[data-bp-grid]', node).addEventListener('click', (event) => {
      const tile = event.target.closest('[data-block]');
      if (!tile) return;
      commitBlock(tile.dataset.block);
    });
    $('[data-bp-apply]', node).addEventListener('click', () => {
      const value = $('[data-bp-input]', node).value.trim();
      if (value) commitBlock(value);
    });
    $('[data-bp-input]', node).addEventListener('keydown', (event) => {
      if (event.key !== 'Enter') return;
      event.preventDefault();
      const value = event.target.value.trim();
      if (value) commitBlock(value);
    });
    $('[data-bp-reset]', node).addEventListener('click', () => commitBlock(''));
    picker.node = node;
    return node;
  }

  function openPicker(key, trigger) {
    const node = ensurePicker();
    if (picker.trigger && picker.trigger !== trigger) {
      picker.trigger.setAttribute('aria-expanded', 'false');
    }
    picker.key = key;
    picker.trigger = trigger;
    picker.category = 'all';
    picker.query = '';
    const meta = BLOCK_KEYS[key] || {};
    $('[data-bp-title]', node).textContent = meta.label || '选择方块';
    $('[data-bp-search]', node).value = '';
    $('[data-bp-input]', node).value = (app.state && app.state.config[key]) || '';
    const resetButton = $('[data-bp-reset]', node);
    resetButton.hidden = key.indexOf('lane_') !== 0;
    resetButton.textContent = key.indexOf('support') >= 0
      ? '跟随支撑方块' : '跟随空 tick 方块';
    node.hidden = false;
    if (trigger) trigger.setAttribute('aria-expanded', 'true');
    positionPicker(trigger);
    renderPickerBody();
    requestAnimationFrame(() => node.classList.add('is-open'));
    setTimeout(() => $('[data-bp-search]', node).focus(), 30);
  }

  function closePicker() {
    const node = picker.node;
    if (!node) return;
    if (picker.trigger) picker.trigger.setAttribute('aria-expanded', 'false');
    node.classList.remove('is-open');
    setTimeout(() => {
      if (!node.classList.contains('is-open')) node.hidden = true;
    }, 130);
    picker.key = null;
  }

  function positionPicker(trigger) {
    const node = picker.node;
    if (!node || !trigger) return;
    const rect = trigger.getBoundingClientRect();
    const width = Math.min(580, window.innerWidth - 24);
    const height = Math.min(470, window.innerHeight - 24);
    let left = rect.left;
    if (left + width > window.innerWidth - 12) left = window.innerWidth - width - 12;
    left = Math.max(12, left);
    const below = window.innerHeight - rect.bottom;
    let top;
    if (below < 300 && rect.top > below) {
      top = rect.top - height - 10;
      node.dataset.side = 'up';
    } else {
      top = rect.bottom + 10;
      node.dataset.side = 'down';
    }
    top = Math.max(12, Math.min(top, window.innerHeight - height - 12));
    node.style.width = width + 'px';
    node.style.maxHeight = height + 'px';
    node.style.left = left + 'px';
    node.style.top = top + 'px';
  }

  function renderPickerBody() {
    const node = picker.node;
    if (!node || !app.state) return;
    const gallery = app.state.blockGallery || [];
    const total = gallery.reduce((sum, group) => sum + group.blocks.length, 0);
    const chips = ['<button class="bp-cat" type="button" data-cat="all">全部 <em>' + total + '</em></button>']
      .concat(gallery.map((group) => (
        '<button class="bp-cat" type="button" data-cat="' + group.id + '">' +
        escapeHtml(group.name) + ' <em>' + group.blocks.length + '</em></button>'
      )));
    const cats = $('[data-bp-cats]', node);
    cats.innerHTML = chips.join('');
    $$('.bp-cat', cats).forEach((chip) => {
      chip.classList.toggle('is-active', chip.dataset.cat === picker.category);
    });

    const query = picker.query;
    const sections = gallery
      .filter((group) => picker.category === 'all' || group.id === picker.category)
      .map((group) => ({
        group,
        blocks: group.blocks.filter((item) => !query
          || item.name.toLowerCase().indexOf(query) >= 0
          || item.id.toLowerCase().indexOf(query) >= 0),
      }))
      .filter((entry) => entry.blocks.length);

    const active = (app.state.config[picker.key] || '').trim();
    const grid = $('[data-bp-grid]', node);
    grid.innerHTML = sections.map((entry) => (
      '<section class="bp-group"><h4>' + escapeHtml(entry.group.name) +
      '<span>' + entry.blocks.length + '</span></h4><div class="bp-tiles">' +
      entry.blocks.map((item) => (
        '<button class="bp-tile' + (item.id === active ? ' is-active' : '') +
        '" type="button" data-block="' + item.id + '" title="' + item.id + '">' +
        '<img alt="" loading="lazy" /><span>' + escapeHtml(item.name) + '</span></button>'
      )).join('') + '</div></section>'
    )).join('');
    $$('.bp-tile', grid).forEach((tile) => {
      const image = $('img', tile);
      applyTexture(image, tile.dataset.block);
    });
    $('[data-bp-empty]', node).hidden = sections.length > 0;
  }

  async function commitBlock(value) {
    const key = picker.key;
    if (!key) return;
    if (value) {
      const info = await fetchBlockInfo(value);
      if (!info || !info.valid) {
        toast('方块 ID 格式不正确：' + value, 'error');
        return;
      }
      if (info.functional) {
        toast(info.name + ' 会被红石激活，不能作为结构方块', 'error');
        return;
      }
    }
    try {
      const data = await api('/api/config', { body: { patch: { [key]: value } } });
      app.dirty = true;
      applyState(data.state);
      toast(value ? '方块已更新为 ' + blockDisplayName(value) : '已恢复跟随空 tick 方块', 'ok');
      closePicker();
      if (app.step === 6 || (app.step === 4 && app.effect === 'lyrics-range')) schedulePreviewReload();
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function fetchBlockInfo(block) {
    if (app.infoCache.has(block)) return app.infoCache.get(block);
    const promise = fetch('/api/block-info?block=' + encodeURIComponent(block), {
      headers: { 'X-Miau-Token': TOKEN },
    }).then((response) => response.json())
      .then((data) => (data && data.ok ? data.info : null))
      .catch(() => null);
    app.infoCache.set(block, promise);
    return promise;
  }

  async function checkBlockInfo(which, block) {
    const host = $('#status-' + which);
    if (!host) return;
    host.className = 'picker-status';
    if (!block) {
      host.classList.add('is-ok');
      host.textContent = '跟随「空 tick 方块」';
      return;
    }
    host.textContent = '正在检查方块 ID…';
    const info = await fetchBlockInfo(block);
    if (!info) {
      host.textContent = '';
      return;
    }
    if (!info.valid) {
      host.className = 'picker-status is-bad';
      host.textContent = 'ID 格式不正确，应为 命名空间:方块ID（如 minecraft:stone）';
      return;
    }
    if (info.functional) {
      host.className = 'picker-status is-bad';
      host.textContent = '✕ ' + info.name + ' 会被红石激活，不能用作结构方块';
      return;
    }
    if (info.hasTexture) {
      host.className = 'picker-status is-ok';
      host.textContent = '✓ ' + info.name + ' · 已找到原版纹理';
    } else {
      host.className = 'picker-status is-warn';
      host.textContent = '◐ ' + info.name + ' · 资源里没有纹理（模组方块正常），预览使用纯色占位';
    }
  }

  function bindBlockPickers() {
    $$('[data-block-key]').forEach((trigger) => {
      trigger.addEventListener('click', (event) => {
        event.stopPropagation();
        const key = trigger.dataset.blockKey;
        if (picker.key === key) {
          closePicker();
          return;
        }
        openPicker(key, trigger);
      });
    });
    document.addEventListener('click', (event) => {
      if (!picker.node || picker.node.hidden) return;
      if (picker.node.contains(event.target)) return;
      if (event.target.closest && event.target.closest('[data-block-key]')) return;
      closePicker();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && picker.node && !picker.node.hidden) closePicker();
    });
    document.addEventListener('scroll', () => {
      if (picker.node && !picker.node.hidden && picker.trigger) positionPicker(picker.trigger);
    }, true);
    window.addEventListener('resize', () => {
      if (picker.node && !picker.node.hidden && picker.trigger) positionPicker(picker.trigger);
    });
    const lamp = $('#toggle-master-lamp');
    if (lamp) {
      lamp.addEventListener('change', () => patchConfig({ curve_master_lamp: lamp.checked }));
    }
  }

  // ── 预览 ─────────────────────────────────────────────────
  function mountPreviewViewer() {
    if (!app.previewViewer) {
      app.previewViewer = new window.MiauViewer($('#preview-canvas'), {
        token: TOKEN,
        onSpeedChange: (speed) => {
          const hint = $('#preview-hint');
          if (hint) hint.textContent = firstPersonHint(speed);
        },
      });
    }
    pushPreview(app.previewViewer);
  }

  function mountEditor() {
    if (!app.editorViewer) {
      app.editorViewer = new window.MiauViewer($('#editor-canvas'), {
        token: TOKEN,
        enabled: true,
        onSelect: (gid) => selectMarker(gid),
        onMarkerMove: onMarkerMove,
      });
    }
    if (!app.editor2d) {
      app.editor2d = new window.MiauEditor2D($('#editor2d-canvas'), {
        onSelect: (gid) => selectMarker(gid, false, true),
        onMarkerMove: onMarkerMove,
      });
    }
    const preview = app.preview;
    const hasLyrics = !!(preview && preview.markers && preview.markers.lyrics);
    const editable = !!(preview && preview.markers && preview.markers.editable && hasLyrics);
    app.editorTarget = editable ? 'lyrics' : 'tracks';
    $('#editor-layout').hidden = !editable;
    $('#editor-locked').hidden = !!editable;
    const chip = $('#editor-mode-chip');
    if (chip) {
      chip.className = 'chip ' + (editable ? 'is-ok' : 'is-off');
      chip.lastElementChild.textContent = editable ? '歌词可调' : '无可调项';
    }
    const panel = $('#lyrics-range-panel');
    if (panel) panel.hidden = !editable;
    if (!editable) return;
    pushPreview(app.editorViewer);
    app.editorViewer.setMarkers(editorMarkerList(), app.editorViewer.selected);
    app.editor2d.setData(preview.bounds, preview.blocks, preview.palette);
    app.editor2d.setMarkers(editorMarkerList(), app.editor2d.selected);
    applyEditorMode(app.editorMode);
    renderLyricsRangePanel();
    setTimeout(() => {
      app.editorViewer.resize();
      app.editor2d.resize();
    }, 40);
  }

  // ── 歌词范围可视化 ───────────────────────────────────────
  function lyricInfo() {
    return app.preview && app.preview.markers ? app.preview.markers.lyrics : null;
  }

  function buildLyricRangeMarkers() {
    const info = lyricInfo();
    if (!info) return [];
    const range = info.range || { x: 0, y: 0, z: 0 };
    const extent = [
      Math.max(2, range.x * 2 + 2),
      Math.max(1.5, range.y * 2 + 2),
      Math.max(0.8, range.z * 2 + 0.8),
    ];
    const center = {
      gid: -1,
      kind: 'lyrics',
      label: info.label || '歌词显示范围',
      x: info.x,
      y: info.y,
      z: info.z,
      side: info.z,
      focusX: info.focusX != null ? info.focusX : info.x,
      scale: extent,
      alpha: 0.16,
      color: [1.0, 0.86, 0.42],
      range: info.range,
      span: info.span,
    };
    const edge = {
      gid: -2,
      kind: 'lyrics-edge',
      label: '随机范围手柄',
      x: info.x,
      y: info.y + Math.max(range.y, 0.5) + 1,
      z: info.z + Math.max(range.z, 0.5) + 0.4,
      side: info.z + Math.max(range.z, 0.5) + 0.4,
      focusX: center.focusX,
      scale: [0.5, 0.5, 0.5],
      alpha: 0.95,
      color: [1.0, 0.68, 0.28],
    };
    return [center, edge];
  }

  function editorMarkerList() {
    if (app.editorTarget === 'lyrics') {
      return buildLyricRangeMarkers();
    }
    return app.preview && app.preview.markers ? app.preview.markers.items : [];
  }

  function syncEditorMarkers() {
    const markers = editorMarkerList();
    if (app.editorViewer) {
      app.editorViewer.setMarkers(markers, app.editorViewer.selected);
    }
    if (app.editor2d) {
      app.editor2d.setMarkers(markers, app.editor2d.selected);
    }
  }

  function renderLyricsRangePanel() {
    const info = lyricInfo();
    if (!info || app.editorTarget !== 'lyrics') return;
    const range = info.range || { x: 0, y: 0, z: 0 };
    const set = (id, value) => {
      const input = $(id);
      if (input && document.activeElement !== input) input.value = value;
    };
    set('#lyric-range-x', range.x);
    set('#lyric-range-y', range.y);
    set('#lyric-range-z', range.z);
    const centerY = info.baseY != null ? Math.round(info.y - info.baseY) : info.y;
    const centerSide = info.baseSide != null ? Math.round(info.z - info.baseSide) : info.z;
    set('#lyric-center-y', centerY);
    set('#lyric-center-side', centerSide);
    const meta = $('#lyrics-range-meta');
    if (meta) {
      meta.textContent = '共 ' + (info.sentences || 0) + ' 句 · tick ' +
        info.firstTick + '–' + info.lastTick + ' · ' +
        (info.follow ? '跟随音乐前进' : '固定在结构开头');
    }
  }

  function bindLyricRangePanel() {
    const commitNumber = (selector, key, transform) => {
      const input = $(selector);
      if (!input) return;
      input.addEventListener('change', () => {
        const value = transform(input.value);
        if (value === undefined) return;
        patchConfig({ [key]: value });
      });
      input.addEventListener('keydown', (event) => {
        if (event.key === 'Enter') input.blur();
      });
    };
    commitNumber('#lyric-center-y', 'lyrics_y_offset',
      (raw) => clampInt(raw, -32, 64, app.state.config.lyrics_y_offset));
    commitNumber('#lyric-center-side', 'lyrics_side_offset',
      (raw) => (raw === '' ? null : clampInt(raw, -128, 128, 0)));
    commitNumber('#lyric-range-x', 'lyrics_jitter_x', (raw) => clampFloat(raw, 0, 32, 0));
    commitNumber('#lyric-range-y', 'lyrics_jitter_y', (raw) => clampFloat(raw, 0, 32, 0));
    commitNumber('#lyric-range-z', 'lyrics_jitter_z', (raw) => clampFloat(raw, 0, 32, 0));
    const reset = $('#lyric-range-reset');
    if (reset) {
      reset.addEventListener('click', () => patchConfig({
        lyrics_jitter_x: 0, lyrics_jitter_y: 0, lyrics_jitter_z: 0,
      }));
    }
  }

  function clampFloat(value, low, high, fallback) {
    const number = Number(value);
    if (!Number.isFinite(number)) return fallback;
    return Math.max(low, Math.min(high, Math.round(number * 2) / 2));
  }

  function onLyricMarkerMove(gid, position, final) {
    const info = lyricInfo();
    if (!info) return;
    if (gid === -1) {
      info.y = position.y;
      info.z = position.side;
      info.side = position.side;
    } else if (gid === -2) {
      const range = info.range || { x: 0, y: 0, z: 0 };
      range.y = Math.max(0, Math.min(32, Math.round((position.y - info.y - 1) * 2) / 2));
      range.z = Math.max(0, Math.min(32, Math.round((position.side - info.z - 0.4) * 2) / 2));
      info.range = range;
    }
    const markers = buildLyricRangeMarkers();
    const center = markers.find((item) => item.gid === -1);
    const edge = markers.find((item) => item.gid === -2);
    if (app.editorViewer) {
      if (center) {
        app.editorViewer.updateMarker(-1, {
          y: center.y, side: center.side, scale: center.scale,
        });
      }
      if (edge) app.editorViewer.updateMarker(-2, { y: edge.y, side: edge.side });
    }
    if (app.editor2d) {
      if (center) app.editor2d.updateMarker(-1, { y: center.y, side: center.side });
      if (edge) app.editor2d.updateMarker(-2, { y: edge.y, side: edge.side });
    }
    renderLyricsRangePanel();

    if (!final) return;
    const patch = {};
    if (gid === -1) {
      patch.lyrics_y_offset = Math.round(position.y - info.baseY);
      patch.lyrics_side_offset = Math.round(position.side - info.baseSide);
    } else {
      patch.lyrics_jitter_y = info.range.y;
      patch.lyrics_jitter_z = info.range.z;
    }
    patchConfig(patch);
  }

  function applyEditorMode(mode) {
    app.editorMode = mode === '2d' ? '2d' : '3d';
    const is2d = app.editorMode === '2d';
    $('#editor-wrap').hidden = is2d;
    $('#editor2d-wrap').hidden = !is2d;
    $('#editor-3d-tools').hidden = is2d;
    $('#editor-2d-tools').hidden = !is2d;
    $$('[data-editor-mode]').forEach((button) => {
      button.classList.toggle('is-active', button.dataset.editorMode === app.editorMode);
    });
    const lyricMode = app.editorTarget === 'lyrics';
    const markerCount = lyricMode
      ? (lyricInfo() ? (lyricInfo().sentences || 0) : 0)
      : (app.preview && app.preview.markers ? app.preview.markers.items.length : 0);
    const label = lyricMode ? markerCount + ' 句歌词' : markerCount + ' 个起始点';
    $('#editor-badge').hidden = is2d;
    $('#editor2d-badge').hidden = !is2d;
    $('#editor-badge').textContent = label;
    $('#editor2d-badge').textContent = is2d ? 'X-Y 切面 · ' + label : label;
    if (is2d) app.editor2d.resize();
    else app.editorViewer.resize();
  }

  function pushPreview(viewer) {
    if (!viewer || !app.preview) return;
    viewer.setData(app.preview.palette, app.preview.blocks, app.preview.bounds);
    if (viewer === app.editorViewer && app.preview.markers) {
      viewer.setMarkers(editorMarkerList(), viewer.selected);
    }
  }

  async function ensurePreview(force, silent) {
    if (!songLoaded()) return;
    if (!force && app.preview && !app.dirty) {
      renderPreviewMeta();
      return;
    }
    const token = ++app.previewToken;
    const loading = $('#preview-loading');
    const editorLoading = $('#editor-loading');
    if (!silent) {
      if (loading) loading.hidden = false;
      if (editorLoading) editorLoading.hidden = false;
    }
    try {
      const data = await api('/api/preview');
      if (token !== app.previewToken) return;
      app.preview = data.preview;
      app.dirty = false;
      pushPreview(app.previewViewer);
      app.editorTarget = lyricInfo() ? 'lyrics' : 'tracks';
      if (app.editorViewer) {
        pushPreview(app.editorViewer);
        app.editorViewer.setMarkers(editorMarkerList(), app.editorViewer.selected);
      }
      if (app.editor2d) {
        app.editor2d.setData(app.preview.bounds, app.preview.blocks, app.preview.palette);
        app.editor2d.setMarkers(editorMarkerList(), app.editor2d.selected);
      }
      renderPreviewMeta();
      if (app.step === 4 && app.effect === 'lyrics-range') mountEditor();
      scheduleSelfTest();
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      if (!silent && token === app.previewToken) {
        if (loading) loading.hidden = true;
        if (editorLoading) editorLoading.hidden = true;
      }
    }
  }

  function renderPreviewMeta() {
    const preview = app.preview;
    if (!preview) return;
    const bounds = preview.bounds;
    $('#preview-badge').textContent =
      bounds.size[0] + ' × ' + bounds.size[1] + ' × ' + bounds.size[2];
    if (app.previewViewer) app.previewViewer.resize();

    const stats = [
      ['方块', preview.stats.blocks.toLocaleString('zh-CN')],
      ['音符盒', preview.stats.noteBlocks.toLocaleString('zh-CN')],
      ['音色', preview.stats.voices + ' 种'],
      ['分组', String(preview.stats.groups)],
      ['虚拟音轨', String(preview.stats.tracks)],
      ['尺寸', bounds.size[0] + '×' + bounds.size[1] + '×' + bounds.size[2]],
    ];
    $('#preview-stats').innerHTML = stats.map((pair) => (
      '<div class="stat-tile"><span>' + pair[0] + '</span><strong>' + pair[1] + '</strong>' +
      (pair[0] === '音色' ? '<em class="stat-note">' +
        escapeHtml((preview.stats.voiceNames || []).slice(0, 4).join(' / ')) + '</em>' : '') +
      '</div>'
    )).join('');

    const legend = preview.counts.slice(0, 8);
    $('#preview-legend').innerHTML = legend.map((entry, index) => (
      '<span class="legend-chip" data-legend="' + index + '">' +
      '<img alt="" /><span>' + prettyBlock(entry.block) + '</span>' +
      '<b>' + entry.count + '</b></span>'
    )).join('');
    $$('#preview-legend .legend-chip').forEach((chip, index) => {
      applyTexture($('img', chip), legend[index].block);
    });

    $('#preview-warnings').innerHTML = preview.warnings.map((text) => (
      '<div class="warning-item">' + escapeHtml(text) + '</div>'
    )).join('');
    updateWarningChip(preview.warnings);
    const lyricInfoNow = lyricInfo();
    $('#editor-badge').textContent = preview.markers.editable
      ? (app.editorTarget === 'lyrics' && lyricInfoNow
        ? (lyricInfoNow.sentences || 0) + ' 句歌词'
        : preview.markers.items.length + ' 个起始点')
      : '只读';
  }

  // ── 自动回放测试 ─────────────────────────────────────────
  function selftestSignature() {
    const groups = app.state ? app.state.groups.map((group) => group.vids.join(',')) : [];
    const config = app.state ? JSON.stringify(app.state.config) : '';
    const blocks = app.preview ? app.preview.stats.blocks : 0;
    return blocks + '|' + groups.join(';') + '|' + config;
  }

  function scheduleSelfTest() {
    if (app.step !== 6 || !songLoaded()) return;
    const signature = selftestSignature();
    if (signature === app.selftestKey) return;
    clearTimeout(app.selftestTimer);
    app.selftestTimer = setTimeout(() => runSelfTest(false, signature), 800);
  }

  async function runSelfTest(manual, signature) {
    if (!songLoaded()) return;
    const button = $('#preview-selftest');
    const host = $('#selftest-panel');
    const token = ++app.selftestToken;
    if (button) { button.disabled = true; button.textContent = '测试中…'; }
    if (host && !app.selftest) {
      host.hidden = false;
      host.innerHTML = '<div class="selftest-head"><span class="spinner"></span>' +
        '正在模拟红石回放…</div>';
    }
    try {
      const data = await api('/api/selftest');
      if (token !== app.selftestToken) return;
      app.selftest = data.selftest;
      app.selftestKey = signature || selftestSignature();
      renderSelfTest();
    } catch (err) {
      if (token !== app.selftestToken) return;
      app.selftest = null;
      if (host) {
        host.hidden = false;
        host.innerHTML = '<div class="selftest-item is-error"><strong>自动测试失败</strong><p>' +
          escapeHtml(err.message) + '</p></div>';
      }
      toast(err.message, 'error');
    } finally {
      if (token === app.selftestToken && button) {
        button.disabled = false;
        button.textContent = '自动测试';
      }
    }
  }

  function renderSelfTest() {
    const host = $('#selftest-panel');
    const result = app.selftest;
    if (!host) return;
    if (!result) { host.hidden = true; return; }
    host.hidden = false;
    if (!result.available) {
      host.innerHTML = '<div class="selftest-head is-off">自动测试</div>' +
        '<div class="selftest-item is-info"><p>' + escapeHtml(result.reason) + '</p></div>';
      return;
    }
    const stats = result.stats || {};
    const ok = result.ok;
    let body = '<div class="selftest-head ' + (ok ? 'is-ok' : 'is-bad') + '">' +
      (ok ? '✓ 自动测试通过' : '✕ 自动测试发现问题') +
      '<span>' + (result.simulated
        ? '完整红石模拟 · ' + result.ticks + ' tick'
        : '结构审计 · ' + result.ticks + ' tick') + '</span></div>';
    if (result.simulated) {
      body += '<div class="selftest-stats">' + [
        ['一致 tick', stats.matched + ' / ' + stats.ticks],
        ['发声', stats.noteEvents + ' / ' + stats.plannedNotes],
        ['缺音', String(stats.missingCount)],
        ['多音', String(stats.extraCount)],
        ['串线', String(stats.strayEvents)],
        ['音量误差', (stats.heardMaxError * 100).toFixed(1) + '%'],
        ['平滑音符', String(stats.volumeShifted)],
      ].map((pair) => '<span><b>' + pair[1] + '</b>' + pair[0] + '</span>').join('') + '</div>';
    }
    body += result.issues.map((item) => {
      const raw = Array.isArray(item.focuses) ? item.focuses
        : (Array.isArray(item.focus) ? [item.focus] : []);
      const points = raw
        .map((point) => (Array.isArray(point)
          ? point.slice(0, 3).map((value) => Math.round(Number(value)))
          : null))
        .filter((point) => point && point.length === 3 &&
          point.every((value) => Number.isFinite(value)));
      const jumpable = points.length > 0;
      const attr = points.map((point) => point.join(',')).join(';');
      const label = points.length > 1 ? '定位 1/' + points.length + ' ›' : '定位';
      return '<div class="selftest-item is-' + item.level +
        (jumpable ? ' is-jumpable' : '') + '"' +
        (jumpable ? ' data-focus="' + attr + '" data-focus-index="-1"' +
          ' tabindex="0" role="button"' : '') + '>' +
        '<strong>' + escapeHtml(item.title) +
        (jumpable ? '<span class="selftest-jump">' + label + '</span>' : '') + '</strong>' +
        '<p>' + escapeHtml(item.detail) + '</p>' +
        (item.advice ? '<em>建议：' + escapeHtml(item.advice) + '</em>' : '') +
        '</div>';
    }).join('');
    if (!ok) {
      body += '<div class="selftest-hint">这可能是程序的未解决 BUG。为了临时避免，可以：' +
        '关闭「静音裁剪」、关闭「双轨音量」，或调大车道间距后重新测试。</div>';
    }
    host.innerHTML = body;
  }

  // 点击自动测试问题 → 在预览里逐个跳到对应方块并短暂发光
  function jumpToIssue(target) {
    const item = target && target.closest ? target.closest('[data-focus]') : null;
    if (!item || !app.previewViewer) return false;
    const points = item.dataset.focus.split(';')
      .map((text) => text.split(',').map(Number))
      .filter((point) => point.length === 3 &&
        point.every((value) => Number.isFinite(value)));
    if (!points.length) return false;
    // 每次点击前进到下一个位置，形成 1/N → 2/N … 的轮换
    let index = Number(item.dataset.focusIndex);
    index = Number.isFinite(index) ? (index + 1) % points.length : 0;
    item.dataset.focusIndex = String(index);
    const badge = item.querySelector('.selftest-jump');
    if (badge) {
      badge.textContent = points.length > 1
        ? '定位 ' + (index + 1) + '/' + points.length + ' ›' : '定位';
    }
    const point = points[index];
    app.previewViewer.focusPoint(point[0], point[1], point[2]);
    const wrap = $('#preview-wrap');
    if (wrap) wrap.scrollIntoView({ behavior: 'smooth', block: 'center' });
    toast('已定位到 (' + point.join(', ') + ')' +
      (points.length > 1 ? ' · ' + (index + 1) + '/' + points.length : ''), 'info');
    return true;
  }

  // 第一人称提示：附带当前移动速度（滚轮可调）
  function firstPersonHint(speed) {
    return '点击画布锁定鼠标 · 移动速度 ' + Math.round(speed) +
      ' 格/秒 · 滚轮调速 · WASD 移动 · 空格上升 · Shift 下降 · Esc 退出';
  }

  function updateWarningChip(warnings) {    const chip = $('#chip-warnings');
    if (!chip) return;
    if (!warnings || !warnings.length) {
      chip.hidden = true;
      chip.title = '';
      return;
    }
    chip.hidden = false;
    $('#chip-warnings-text').textContent = '警告 ' + warnings.length + ' 条';
    chip.title = warnings.join('\n');
  }

  function prettyBlock(block) {
    const id = String(block).split('[')[0].replace('minecraft:', '');
    return id.replace(/_/g, ' ');
  }

  function bindPreviewControls() {
    $$('[data-view]').forEach((button) => {
      button.addEventListener('click', () => {
        if (!app.previewViewer) return;
        app.previewViewer.setView(button.dataset.view);
        markToolActive(button);
      });
    });
    $$('[data-editor-view]').forEach((button) => {
      button.addEventListener('click', () => {
        if (!app.editorViewer) return;
        app.editorViewer.setView(button.dataset.editorView);
        markToolActive(button);
      });
    });
    $$('[data-editor-mode]').forEach((button) => {
      button.addEventListener('click', () => applyEditorMode(button.dataset.editorMode));
    });
    $$('[data-edit2d-zoom]').forEach((button) => {
      button.addEventListener('click', () => {
        if (!app.editor2d) return;
        const action = button.dataset.edit2dZoom;
        if (action === 'in') app.editor2d.zoomBy(1.25);
        else if (action === 'out') app.editor2d.zoomBy(1 / 1.25);
        else app.editor2d.fit();
      });
    });
    $('#preview-reset').addEventListener('click', () => {
      if (app.previewViewer) app.previewViewer.resetCamera();
    });
    $('#editor-reset-cam').addEventListener('click', () => {
      if (app.editorMode === '2d') {
        if (app.editor2d) app.editor2d.fit();
      } else if (app.editorViewer) {
        app.editorViewer.resetCamera();
      }
    });
    const cameraButton = $('#preview-camera-mode');
    if (cameraButton) {
      cameraButton.addEventListener('click', () => {
        if (!app.previewViewer) return;
        const next = app.previewViewer.cameraMode === 'first' ? 'orbit' : 'first';
        app.previewViewer.setCameraMode(next);
        cameraButton.classList.toggle('is-active', next === 'first');
        const label = $('#preview-camera-label');
        if (label) label.textContent = next === 'first' ? '第一人称' : '环绕视角';
        const hint = $('#preview-hint');
        if (hint) {
          hint.textContent = next === 'first'
            ? firstPersonHint(app.previewViewer.moveSpeed)
            : '左键旋转 · 中键 / 右键平移 · 滚轮缩放';
        }
        toast(next === 'first' ? '已切换到第一人称：点击画布锁定鼠标' : '已切换回环绕视角', 'info');
      });
    }
    $('#preview-refresh').addEventListener('click', () => {
      app.dirty = true;
      ensurePreview(true);
    });
    const selftestButton = $('#preview-selftest');
    if (selftestButton) {
      selftestButton.addEventListener('click', () => {
        app.selftestKey = '';
        runSelfTest(true, '');
      });
    }
    const selftestHost = $('#selftest-panel');
    if (selftestHost) {
      selftestHost.addEventListener('click', (event) => {
        jumpToIssue(event.target);
      });
      selftestHost.addEventListener('keydown', (event) => {
        if (event.key !== 'Enter' && event.key !== ' ') return;
        if (!event.target.closest('[data-focus]')) return;
        event.preventDefault();
        jumpToIssue(event.target);
      });
    }
  }

  function markToolActive(button) {
    const group = button.parentElement;
    $$('.tool', group).forEach((item) => item.classList.toggle('is-active', item === button));
  }

  // ── 编辑器 ───────────────────────────────────────────────
  function renderMarkerList() {
    const host = $('#marker-list');
    if (!host) return;
    const preview = app.preview;
    if (!preview || !preview.markers.editable) {
      host.innerHTML = '<p class="field-hint">切换成可编辑排版后，这里会列出每个分组的起始方块。</p>';
      return;
    }
    host.innerHTML = preview.markers.items.map((marker) => (
      '<div class="marker-row" data-gid="' + marker.gid + '">' +
      '<span class="marker-dot"></span>' +
      '<div class="marker-name"><strong>' + marker.label + '</strong>' +
      '<span>' + escapeHtml((marker.names || []).join(' / ') || (marker.tracks.length + ' 条轨道')) +
      '</span></div>' +
      '<div class="marker-field"><label>Y</label>' +
      '<input class="marker-input" data-field="y" type="number" step="1" value="' + marker.y + '" /></div>' +
      '<div class="marker-field"><label>Z</label>' +
      '<input class="marker-input" data-field="side" type="number" step="1" value="' + marker.side + '" /></div>' +
      '<button class="marker-locate" type="button">定位到这一组</button>' +
      '</div>'
    )).join('');

    $$('#marker-list .marker-row').forEach((row) => {
      const gid = Number(row.dataset.gid);
      row.addEventListener('click', (event) => {
        if (event.target.tagName === 'INPUT') return;
        selectMarker(gid, true);
      });
      $$('input', row).forEach((input) => {
        input.addEventListener('change', () => {
          const marker = app.preview.markers.items.find((item) => item.gid === gid);
          if (!marker) return;
          const y = clampInt($('[data-field="y"]', row).value, -24, 96, marker.y);
          const side = clampInt($('[data-field="side"]', row).value, -128, 128, marker.side);
          applyMarker(gid, { y, side });
        });
      });
    });
    if (app.editorViewer && app.editorViewer.selected != null) {
      selectMarker(app.editorViewer.selected, false);
    }
  }

  function clampInt(value, low, high, fallback) {
    const number = parseInt(value, 10);
    if (Number.isNaN(number)) return fallback;
    return Math.max(low, Math.min(high, number));
  }

  function selectMarker(gid, focus, from2d) {
    if (!app.preview || !app.preview.markers) return;
    if (app.editorViewer) {
      app.editorViewer.setSelected(gid);
      if (focus && !from2d) app.editorViewer.focusMarker(gid);
    }
    if (app.editor2d) {
      app.editor2d.setSelected(gid);
      if (focus && from2d) app.editor2d.focusMarker && app.editor2d.focusMarker(gid);
    }
    $$('#marker-list .marker-row').forEach((row) => {
      row.classList.toggle('is-selected', Number(row.dataset.gid) === gid);
    });
  }

  function applyMarker(gid, position) {
    if (!app.preview) return;
    const marker = app.preview.markers.items.find((item) => item.gid === gid);
    if (!marker) return;
    marker.y = position.y;
    marker.side = position.side;
    marker.z = position.side;
    if (app.editorViewer) app.editorViewer.updateMarker(gid, position);
    if (app.editor2d) app.editor2d.updateMarker(gid, position);
    const row = $('#marker-list .marker-row[data-gid="' + gid + '"]');
    if (row) {
      $('[data-field="y"]', row).value = position.y;
      $('[data-field="side"]', row).value = position.side;
      row.classList.add('is-selected');
    }
    scheduleOffsets();
  }

  function onMarkerMove(gid, position, final) {
    if (gid === -1 || gid === -2) {
      onLyricMarkerMove(gid, position, final);
      return;
    }
    applyMarker(gid, position);
    if (final) {
      clearTimeout(app.offsetTimer);
      app.offsetTimer = 0;
      saveOffsets();
    }
  }

  const scheduleOffsets = debounce(() => {
    if (app.editorViewer && app.editorViewer.mode === 'marker') return;
    saveOffsets();
  }, 400);

  async function saveOffsets() {
    if (!app.preview || !app.preview.markers) return;
    const offsets = {};
    app.preview.markers.items.forEach((marker) => {
      offsets[marker.gid] = { y: marker.y, side: marker.side };
    });
    try {
      await api('/api/offsets', { body: { offsets: offsets } });
      app.dirty = true;
      if (app.step === 5) {
        // 重新计算结构，让方块跟随新的起点（静默刷新，避免遮罩打断拖拽）
        await ensurePreview(true, true);
      }
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  async function resetOffsets() {
    try {
      const data = await api('/api/offsets/reset', { body: {} });
      app.dirty = true;
      applyState(data.state);
      if (app.editorViewer) app.editorViewer.selected = null;
      if (app.editor2d) app.editor2d.selected = null;
      await ensurePreview(true);
      toast('轨道位置已恢复默认', 'ok');
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ── 导出 ─────────────────────────────────────────────────
  function renderExportSummary() {
    if (!app.state || !app.state.song) return;
    const state = app.state;
    const config = state.config;
    const style = state.styles.find((item) => item.id === config.layout_style);
    const masterCount = (config.curve_master_layers || []).length;
    const items = [
      ['歌曲', state.song.name, state.song.notes + ' 音符 · ' + state.song.seconds + ' 秒'],
      ['音轨', state.tracks.length + ' 条 / ' + state.groups.length + ' 组',
        state.tracks.filter((track) => track.stereo).length + ' 条立体声'],
      ['排版', style ? style.name : config.layout_style,
        config.layout_style === 'curve' ? masterCount + ' 条主音轨' : '传统排版'],
      ['空 tick 方块', prettyBlock(config.empty_block), config.empty_block],
      ['支撑方块', prettyBlock(config.support_block), config.support_block],
      ['歌词字幕', (state.lyrics || {}).imported
        ? ((config.lyrics_enabled !== false)
          ? (state.lyrics.imported + ' 条 / ' + (state.lyrics.sentences || 0) + ' 句')
          : '已关闭')
        : '未导入',
        (state.lyrics || {}).imported && config.lyrics_enabled !== false
          ? '颜色 ' + (config.lyrics_color || 'white') + ' · 断句 ' +
            config.lyrics_char_threshold + ' tick'
          : '歌词总开关关闭'],
      ['粒子特效', config.particles_enabled && (config.particles_layers || []).length
        ? (config.particles_layers || []).length + ' 条音轨'
        : '未启用',
        config.particles_enabled ? '拖尾 ' + config.particles_trail + ' · 高 ' +
          config.particles_height + ' · ' + (config.particles_curve || 'arc') : 'MiauParticleEffects'],
      ['矿车', config.layout_style === 'curve' && config.curve_minecart ? '跟随开启' : '不生成',
        config.layout_style === 'curve' ? '隐形矿车链' : '传统排版无需矿车'],
    ];
    $('#export-summary').innerHTML = items.map((item) => (
      '<div class="summary-item"><span>' + item[0] + '</span><strong>' +
      escapeHtml(item[1]) + '</strong><em>' + escapeHtml(item[2]) + '</em></div>'
    )).join('');
  }

  async function generate() {
    const path = $('#output-path').value.trim();
    if (!path) {
      toast('请填写输出路径', 'error');
      return;
    }
    let ticks = null;
    const rawTicks = $('#export-ticks').value.trim();
    if (rawTicks) {
      const parsed = parseInt(rawTicks, 10);
      if (Number.isNaN(parsed) || parsed < 1) {
        toast('导出长度必须是大于 0 的整数', 'error');
        return;
      }
      ticks = parsed;
    }
    const button = $('#btn-generate');
    const original = button.innerHTML;
    button.disabled = true;
    button.textContent = '生成中…';
    try {
      const data = await api('/api/generate', { body: { path: path, ticks: ticks } });
      app.generated = data.result;
      $('#export-result').hidden = false;
      $('#result-path').textContent = data.result.path;
      $('#result-stats').innerHTML = [
        ['方块', data.result.blocks.toLocaleString('zh-CN')],
        ['tick', String(data.result.ticks)],
        ['大小', formatSize(data.result.size)],
      ].map((pair) => '<div><dt>' + pair[0] + '</dt><dd>' + pair[1] + '</dd></div>').join('');
      $('#export-warnings').innerHTML = (data.result.warnings || []).map((text) => (
        '<div class="warning-item">' + escapeHtml(text) + '</div>'
      )).join('');
      app.dirty = true;
      toast('结构已生成', 'ok');
      const dataState = await api('/api/state');
      applyState(dataState.state);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      button.disabled = false;
      button.innerHTML = original;
    }
  }

  function formatSize(bytes) {
    if (bytes > 1024 * 1024) return (bytes / 1024 / 1024).toFixed(2) + ' MB';
    if (bytes > 1024) return Math.round(bytes / 1024) + ' KB';
    return bytes + ' B';
  }

  // ── 歌曲 ─────────────────────────────────────────────────
  async function loadSong(path) {
    if (!path) {
      toast('请填写 .nbs 文件路径', 'error');
      return;
    }
    const button = $('#btn-load-song');
    button.disabled = true;
    try {
      const data = await api('/api/song', { body: { path: path } });
      app.preview = null;
      app.dirty = true;
      app.generated = null;
      app.selftest = null;
      app.selftestKey = '';
      renderSelfTest();
      updateWarningChip([]);
      $('#export-result').hidden = true;
      applyState(data.state);
      toast('已载入 ' + data.state.song.name, 'ok');
      go(2);
    } catch (err) {
      toast(err.message, 'error');
    } finally {
      button.disabled = false;
    }
  }

  async function pickFile(kind, targetInput, autoLoad) {
    try {
      const data = await api('/api/pick', { body: { kind: kind } });
      if (!data.path) return;
      targetInput.value = data.path;
      if (autoLoad) loadSong(data.path);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  // ── 绑定 ─────────────────────────────────────────────────
  function bindEffectTabs() {
    $$('#effect-tabs [data-effect]').forEach((button) => {
      button.addEventListener('click', () => setEffect(button.dataset.effect));
    });
  }

  function bindLayoutControls() {
    $$('#layout-mode [data-layout-mode]').forEach((button) => {
      button.addEventListener('click', () => {
        const mode = button.dataset.layoutMode;
        const styles = (app.state && app.state.styles) || [];
        const current = app.state && app.state.config.layout_style;
        const meta = styles.find((item) => item.id === current);
        const currentMode = meta && meta.mode === 'volume' ? 'volume' : 'normal';
        if (mode === currentMode) return;
        patchConfig({ layout_style: mode === 'volume' ? 'curve' : 'flat' });
      });
    });
    const reset = $('#layout-reset');
    if (reset) reset.addEventListener('click', resetLayoutOffsets);
  }

  function bindStatic() {
    bindPreviewControls();
    bindBlockPickers();
    bindLyricsControls();
    bindParticleControls();
    $('#btn-load-song').addEventListener('click', () => loadSong($('#song-path').value.trim()));
    $('#song-path').addEventListener('keydown', (event) => {
      if (event.key === 'Enter') loadSong($('#song-path').value.trim());
    });
    $('#btn-pick-song').addEventListener('click', () =>
      pickFile('nbs', $('#song-path'), true));
    $('#btn-pick-output').addEventListener('click', () =>
      pickFile('schem', $('#output-path'), false));
    $('#btn-generate').addEventListener('click', generate);
    $('#btn-open-folder').addEventListener('click', async () => {
      if (!app.generated) return;
      try {
        await api('/api/open-folder', { body: { path: app.generated.path } });
      } catch (err) {
        toast(err.message, 'error');
      }
    });
    $('#btn-again').addEventListener('click', () => {
      go(1);
      $('#song-path').focus();
    });
    $('#brand-home').addEventListener('click', (event) => {
      event.preventDefault();
      go(1);
    });
    $('#btn-reload').addEventListener('click', () => location.reload());
    $('#chip-warnings').addEventListener('click', () => {
      if (app.step !== 7) go(7);
      setTimeout(() => {
        const target = $('#preview-warnings');
        if (target && target.firstElementChild) {
          target.scrollIntoView({ behavior: 'smooth', block: 'center' });
        }
      }, 140);
    });
    bindLyricRangePanel();
    bindLayoutControls();
    bindEffectTabs();

    $$('#auto-group .seg').forEach((button) => {
      button.addEventListener('click', async () => {
        try {
          const data = await api('/api/auto-group', {
            body: { mode: Number(button.dataset.mode) },
          });
          app.dirty = true;
          applyState(data.state);
          toast('已重新分组', 'ok');
        } catch (err) {
          toast(err.message, 'error');
        }
      });
    });

    const dialog = $('#help-dialog');
    $('#btn-help').addEventListener('click', () => dialog.showModal());
    $('#help-close').addEventListener('click', () => dialog.close());
    dialog.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });

    window.addEventListener('resize', debounce(() => {
      if (app.previewViewer) app.previewViewer.resize();
      if (app.editorViewer) app.editorViewer.resize();
      if (app.editor2d) app.editor2d.resize();
    }, 150));
  }

  async function boot() {
    renderRail();
    bindStatic();
    try {
      const data = await api('/api/state');
      applyState(data.state);
      go(1);
    } catch (err) {
      toast(err.message, 'error');
    }
  }

  boot();
})();
