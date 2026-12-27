// SPDX-License-Identifier: Apache-2.0
(function () {
  'use strict';

  var CLOCKS = [
    ['', 'Screen picks'], ['stack', 'Stacked'], ['words', 'In words'], ['poster', 'Poster'],
    ['flip', 'Flip board'], ['seg', 'Seven-segment'], ['analog', 'Analog'],
    ['contour', 'Contour'], ['bulge', 'Bulge'], ['qlock', 'Word grid'],
  ];
  // Mirrors FONTS in @pineda-web/tokens (and themes.py's FONTS); '' is the theme's own.
  var FONTS = [
    ['', "Theme's own"], ['google_sans_flex', 'Google Sans Flex'],
    ['atkinson_next', 'Atkinson Hyperlegible Next'], ['zalando_sans', 'Zalando Sans'],
    ['geist', 'Geist'], ['mona_sans', 'Mona Sans'], ['inter', 'Inter'],
    ['inter_display', 'Inter Display'], ['instrument_sans', 'Instrument Sans'], ['hanken_grotesk', 'Hanken Grotesk'],
    ['schibsted_grotesk', 'Schibsted Grotesk'], ['host_grotesk', 'Host Grotesk'],
    ['parkinsans', 'Parkinsans'], ['funnel_display', 'Funnel Display'],
    ['unbounded', 'Unbounded'], ['bricolage', 'Bricolage Grotesque'], ['fredoka', 'Fredoka'],
    ['instrument_serif', 'Instrument Serif'], ['young_serif', 'Young Serif'],
    ['playfair', 'Playfair'], ['newsreader', 'Newsreader'], ['geist_mono', 'Geist Mono'],
    ['caveat', 'Caveat'], ['pixelify_sans', 'Pixelify Sans'], ['jacquard_24', 'Jacquard 24'],
    ['jost', 'Jost'],
    ['roboto', 'Roboto'], ['aileron', 'Aileron'],
  ];
  function fontName(id) {
    var f = FONTS.filter(function (x) { return x[0] === id; })[0];
    return f ? f[1] : '';
  }
  function specimen(id) { return '"pf-' + id + '", system-ui, sans-serif'; }
  // A face per font for the picker's specimens; each loads only once drawn.
  var fontFaces = document.createElement('style');
  FONTS.slice(1).forEach(function (f) {
    fontFaces.textContent += '@font-face{font-family:"pf-' + f[0] + '";font-weight:100 900;'
      + 'font-display:swap;src:url("/menu/fonts/' + f[0] + '.woff2")}';
  });
  document.head.appendChild(fontFaces);
  // Which theme colour each card is painted with (mirrors the SPA's <Card accent>).
  var ACCENT = {
    clock: 'clock', weather: 'weather', forecast: 'forecast', affirmation: 'affirmation',
    traffic: 'affirmation', phrase: 'phrase', 'now-playing': 'nowPlaying',
    countdown: 'countdown', moon: 'moon', 'moon-climate': 'moon', 'home-cams': 'moon',
  };
  var HIDDEN_CARDS = { 'daily-content': true }; // feeds other cards, no face of its own
  var TIMER_MIN = [1, 3, 5, 10, 15, 20, 30, 45, 60];
  var REDUCED = window.matchMedia('(prefers-reduced-motion: reduce)');

  var S = {
    display: null, themes: [], cards: {}, view: null,
    pinRequired: true, photo: null, timers: [], alarms: [], alarmsDown: false,
  };

  function $(id) { return document.getElementById(id); }
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    for (var k in attrs || {}) {
      if (k === 'text') n.textContent = attrs[k];
      else if (k === 'html') n.innerHTML = attrs[k];
      else if (k.slice(0, 2) === 'on') n.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] !== null && attrs[k] !== undefined && attrs[k] !== false) {
        n.setAttribute(k, attrs[k]);
      }
    }
    (kids || []).forEach(function (c) { if (c) n.appendChild(c); });
    return n;
  }

  function call(path, method, body, headers) {
    var opts = { method: method || 'GET', headers: headers || {} };
    if (body !== undefined) {
      opts.headers['content-type'] = 'application/json';
      opts.body = JSON.stringify(body);
    }
    return fetch(path, opts).then(function (r) {
      if (r.status === 401) {
        // This browser was disconnected: back to the pairing page.
        location.replace('/pair?next=' + encodeURIComponent('/menu' + location.hash));
        return new Promise(function () {});
      }
      if (!r.ok) {
        return r.json().catch(function () { return {}; }).then(function (b) {
          var e = new Error('HTTP ' + r.status);
          e.status = r.status;
          e.detail = typeof b.detail === 'string' ? b.detail : null;
          throw e;
        });
      }
      return r.status === 200 || r.status === 201 ? r.json() : null;
    });
  }

  var toastTimer = null;
  function toast(text) {
    var old = document.querySelector('.toast');
    if (old) old.remove();
    var t = el('div', { class: 'toast', role: 'status', text: text });
    document.body.appendChild(t);
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { t.remove(); }, 2200);
  }
  function failed(what) {
    return function () { toast("Couldn't " + what + '. Check the Wi-Fi and try again.'); };
  }

  // ── What it shows ─────────────────────────────────────────────────
  var SHOWS = [
    { id: 'photo', name: 'Photo Clock', hint: 'Full-screen photos with live clock' },
    { id: 'cards', name: 'Dashboard Cards', hint: 'Weather, calendar, news, and widgets' },
    { id: 'cameras', name: 'Cameras', hint: 'Live doorbell and security camera feeds' },
    { id: 'mix', name: 'Cards + Cameras', hint: 'Essential cards alongside camera feeds' },
  ];
  var SC = { snapshot: false };

  function isTall(d) { return (d.viewport_h || 0) > (d.viewport_w || 0); }
  function showsOf(d) {
    if (d.night_clock_hold) return d.night_clock_photo ? 'photo' : null;
    if (d.alternate) return null;
    var g = d.grid;
    if (!g) return 'cards';
    var cams = g.items.some(function (i) { return i.card === 'home-cams'; });
    if (cams && g.items.length === 1) return 'cameras';
    return cams ? 'mix' : null;
  }

  // The display's own settings: what it shows, its name, which way it stands.
  function renderThisScreen() {
    var d = S.display;
    var shows = showsOf(d);
    var chips = $('shows');
    chips.innerHTML = '';
    SHOWS.forEach(function (x) {
      chips.appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: x.name,
        'aria-checked': shows === x.id ? 'true' : 'false',
        onclick: function () {
          if (shows === x.id) return;
          call('/api/display/shows', 'PUT', { shows: x.id })
            .then(function (nd) { S.display = nd; return refreshView(); })
            .then(function () { renderAll(); toast(d.name + ' now shows ' + x.name); })
            .catch(failed('change what it shows'));
        },
      }));
    });
    if (document.activeElement !== $('sc-rename')) $('sc-rename').value = d.name || '';
    renderTurn();
  }
  // Which way the kiosk's screen stands: landscape, portrait, or either one flipped
  // over. Only the kiosk can be turned from here (/api/control/rotation).
  var TURNS = [
    { id: 'wide', name: 'Landscape', to: 'normal' },
    { id: 'tall', name: 'Portrait', to: '90' },
    { id: 'flip', name: 'Flip 180°' },
  ];
  var FLIPPED = { normal: '180', '180': 'normal', '90': '270', '270': '90' };
  var turnNow = null;
  function renderTurn() {
    var wrap = $('turn-w');
    wrap.hidden = !SC.snapshot;
    if (wrap.hidden) return;
    if (turnNow === null) {
      turnNow = '';
      call('/api/control/rotation')
        .then(function (r) { turnNow = r.rotation; renderTurn(); })
        .catch(function () { turnNow = null; wrap.hidden = true; });
    }
    var tall = turnNow === '90' || turnNow === '270';
    var chips = $('turn');
    chips.innerHTML = '';
    TURNS.forEach(function (x) {
      var on = x.id === 'tall' ? tall : x.id === 'wide' ? !!turnNow && !tall : false;
      chips.appendChild(el('button', {
        type: 'button', class: 'chip', text: x.name,
        role: x.to ? 'radio' : null,
        'aria-checked': x.to ? (on ? 'true' : 'false') : null,
        disabled: turnNow ? null : '',
        onclick: function () {
          var to = x.to || FLIPPED[turnNow];
          if (!to || (x.to && on)) return;
          call('/api/control/rotation', 'PUT', { rotation: to })
            .then(function (r) {
              turnNow = r.rotation;
              renderTurn();
              toast(S.display.name + (x.to ? ' is now ' + x.name.toLowerCase() : ' flipped 180°'));
            })
            .catch(failed('turn the screen'));
        },
      }));
    });
  }
  $('sc-rename-go').addEventListener('click', function () {
    var name = $('sc-rename').value.trim();
    if (!name || name === S.display.name) return;
    $('sc-rename').blur();
    saveDisplay({ name: name }, 'rename the screen')
      .then(function () { toast('Renamed to ' + name); });
  });

  function theme(name) {
    return S.themes.filter(function (t) { return t.name === name; })[0] || null;
  }
  // What the screen is showing right now: the display's theme, or its night
  // twin when the server has already switched to it.
  function shownTheme() {
    var base = theme(S.display.theme);
    var live = theme(S.view && S.view.theme);
    if (base && live && base.night === live.name) return live;
    return live && live.name === S.display.theme ? live : base || live;
  }
  // The screen's card order, switched-off cards included: they keep their
  // place, so switching one back on puts it where it was.
  function stack() {
    return (S.display.card_stack || S.display.card_stack || []).slice();
  }
  function offCards() {
    return (S.display.cards_off || []).slice();
  }
  function heroId() {
    return S.view && S.view.hero && S.view.hero.kind === 'card' ? S.view.hero.card : null;
  }
  // The biggest box of a hand-placed layout, first in reading order on a tie.
  function gridHero(grid) {
    var best = null;
    grid.items.slice().sort(function (a, b) { return a.y - b.y || a.x - b.x; })
      .forEach(function (i) { if (!best || i.w * i.h > best.w * best.h) best = i; });
    return best;
  }
  function cardName(id) {
    var c = S.cards[id];
    if (c) return c.name;
    return id.replace(/-/g, ' ').replace(/^./, function (m) { return m.toUpperCase(); });
  }

  function rgb(hex) {
    var h = hex.replace('#', '');
    if (h.length === 3) h = h.replace(/./g, '$&$&');
    var n = parseInt(h.slice(0, 6), 16);
    return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
  }
  function isDark(hex) {
    var c = rgb(hex);
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2] < 128;
  }
  function tileColour(t, id) {
    var key = ACCENT[id] || 'generic';
    return (t.cards && (t.cards[key] || t.cards.generic)) || null;
  }

  // ── Dark mode (phone companion) ────────────────────────────────────
  function getSavedDarkMode() {
    try {
      var m = localStorage.getItem('pineda_menu_dark_mode');
      if (m) return m;
      var match = document.cookie.match(/(?:^|; )pineda_menu_dark_mode=([^;]*)/);
      if (match) return decodeURIComponent(match[1]);
    } catch (e) {}
    return 'dark';
  }

  function setDarkMode(mode, save) {
    if (save !== false) {
      try {
        localStorage.setItem('pineda_menu_dark_mode', mode);
        var exp = new Date(Date.now() + 365 * 24 * 3600 * 1000).toUTCString();
        var cookieVal = 'pineda_menu_dark_mode=' + encodeURIComponent(mode);
        document.cookie = cookieVal + '; expires=' + exp + '; path=/; SameSite=Lax';
      } catch (e) {}
    }
    var sysDark = window.matchMedia && window.matchMedia('(prefers-color-scheme: dark)').matches;
    var isDark = mode === 'dark' || (mode === 'system' && sysDark);
    document.documentElement.classList.toggle('dark-theme', isDark);
    document.documentElement.classList.toggle('light-theme', !isDark);
    document.documentElement.setAttribute('data-color-mode', mode);
    document.documentElement.style.colorScheme = isDark ? 'dark' : 'light';
    var themeColorMeta = $('theme-color');
    if (themeColorMeta) {
      themeColorMeta.setAttribute('content', isDark ? '#000000' : '#f7f6f2');
    }
    var btn = $('dark-toggle');
    if (btn) {
      var icon = btn.querySelector('.dark-icon') || btn;
      icon.innerHTML = isDark ? MOON_SVG : SUN_SVG;
      btn.setAttribute('aria-label', isDark ? 'Switch to light mode' : 'Switch to dark mode');
      btn.title = isDark ? 'Dark mode (tap for light)' : 'Light mode (tap for dark)';
    }
  }

  var MOON_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M20 14.5A8 8 0 0 1 9.5 4 '
    + '8 8 0 1 0 20 14.5z"/></svg>';
  var SUN_SVG = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" '
    + 'stroke-width="1.8" stroke-linecap="round"><circle cx="12" cy="12" r="4"/><path d="M12 2.5v2M12 '
    + '19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4"/></svg>';

  function cycleDarkMode() {
    var cur = document.documentElement.getAttribute('data-color-mode') || getSavedDarkMode();
    var next = (cur === 'dark') ? 'light' : 'dark';
    setDarkMode(next, true);
  }

  // ── Paint ─────────────────────────────────────────────────────────
  function paint() {
    var t = shownTheme();
    if (!t) return;
    var root = document.documentElement.style;
    root.setProperty('--screen-stage', t.stage);
    root.setProperty('--screen-ink', t.on_stage);
    root.setProperty('--screen-ink-rgb', rgb(t.on_stage).join(', '));
    root.setProperty('--accent', t.accent);
    root.setProperty('--on-card', t.on_card);
  }

  function clockText() {
    var d = new Date();
    var h = d.getHours() % 12 || 12;
    return h + ':' + String(d.getMinutes()).padStart(2, '0');
  }

  function renderMini() {
    var t = shownTheme();
    var mini = $('mini');
    // The screen's own shape; a tall tablet's is kept short enough to leave
    // the page room under the pinned header.
    var vw = S.display.viewport_w, vh = S.display.viewport_h;
    if (vw && vh) {
      mini.style.aspectRatio = vw + ' / ' + vh;
      $('mini-frame').style.width =
        vh > vw ? 'calc(26vh * ' + (vw / vh).toFixed(3) + ' + 14px)' : '';
      $('mini-frame').style.marginInline = vh > vw ? 'auto' : '';
    }
    mini.innerHTML = '';
    if (S.display.grid) return renderMiniGrid(t, mini, S.display.grid);
    // A wall panel on its side lays its cards out in two columns, the hero
    // across both (the web app's "tall" tier); otherwise four, the hero 2x2.
    var tall = isTall(S.display) && (S.display.viewport_w || 0) > 1100;
    var cols = tall ? 2 : 4;
    mini.style.gridTemplateColumns = tall ? 'repeat(2, minmax(0, 1fr))' : '';
    var hero = heroId();
    var ids = (hero ? [hero] : []).concat(
      ((S.view && S.view.cards) || []).map(function (c) { return c.id; }),
    );
    // Beside a wide screen's hero sit four more cards; a tall one's has none.
    var rest = Math.max(0, ids.length - (hero ? (tall ? 1 : 5) : 0));
    var rows = (hero ? 2 : 0) + Math.ceil(rest / cols) || 1;
    mini.style.gridTemplateRows = 'repeat(' + rows + ', minmax(0, 1fr))';
    ids.forEach(function (id, i) {
      var tile = el('div', { class: 'tile' + (i === 0 && hero ? ' hero' : '') });
      // Two to a row, an odd one out takes the whole last row, as there.
      if (tall && rest % 2 && i === ids.length - 1) tile.style.gridColumn = 'span 2';
      var colour = t && tileColour(t, id);
      if (colour) tile.style.setProperty('--tile', colour);
      else tile.classList.add('plain');
      if (id === 'clock') {
        tile.classList.add('clock');
        tile.appendChild(el('span', { text: clockText() }));
      } else {
        if (id === 'photo' && S.photo) {
          tile.classList.add('photo');
          tile.style.backgroundImage =
            'url("/api/photos/' + encodeURIComponent(S.photo) + '/thumb")';
        }
        tile.appendChild(el('span', { text: cardName(id) }));
      }
      mini.appendChild(tile);
    });
    mini.style.setProperty('--dim', String(1 - (S.display.brightness || 1)));
  }

  // A hand-placed layout: every tile in its own box, as on the screen.
  function renderMiniGrid(t, mini, grid) {
    var rows = grid.items.reduce(function (n, i) { return Math.max(n, i.y + i.h); }, 1);
    var big = gridHero(grid);
    mini.style.gridTemplateColumns = 'repeat(' + grid.cols + ', minmax(0, 1fr))';
    mini.style.gridTemplateRows = 'repeat(' + rows + ', minmax(0, 1fr))';
    grid.items.forEach(function (item) {
      var id = item.card;
      var tile = el('div', { class: 'tile placed' + (big && big.card === id ? ' big' : '') });
      tile.style.gridColumn = (item.x + 1) + ' / span ' + item.w;
      tile.style.gridRow = (item.y + 1) + ' / span ' + item.h;
      var colour = t && tileColour(t, id);
      if (colour) tile.style.setProperty('--tile', colour);
      else tile.classList.add('plain');
      if (id === 'photo' && S.photo) {
        tile.classList.add('photo');
        tile.style.backgroundImage =
          'url("/api/photos/' + encodeURIComponent(S.photo) + '/thumb")';
      }
      tile.appendChild(el('span', { text: id === 'clock' ? clockText() : cardName(id) }));
      mini.appendChild(tile);
    });
    mini.style.setProperty('--dim', String(1 - (S.display.brightness || 1)));
  }

  // ── Look ──────────────────────────────────────────────────────────
  function renderLook() {
    var list = $('swatches');
    list.innerHTML = '';
    S.themes.filter(function (t) { return !/_night$/.test(t.name); }).forEach(function (t) {
      var on = t.name === S.display.theme;
      var scr = el('span', { class: 'scr', 'aria-hidden': 'true' });
      scr.style.background = t.stage;
      ['weather', 'clock', 'affirmation'].forEach(function (k) {
        var i = el('i');
        i.style.background = (t.cards && t.cards[k]) || t.accent;
        scr.appendChild(i);
      });
      list.appendChild(el('li', {}, [
        el('button', {
          type: 'button', class: 'swatch', role: 'radio', 'aria-checked': on ? 'true' : 'false',
          onclick: function () { if (!on) saveDisplay({ theme: t.name }, 'change the theme'); },
        }, [scr, el('span', { class: 'name display', text: t.label })]),
        t.custom ? el('button', {
          type: 'button', class: 'swatch-edit', text: 'Edit',
          'aria-label': 'Edit ' + t.label,
          onclick: function () { openMaker(t); },
        }) : null,
      ]));
    });
    list.appendChild(el('li', {}, [
      el('button', {
        type: 'button', class: 'swatch make', onclick: function () { openMaker(null); },
      }, [
        el('span', {
          class: 'scr', 'aria-hidden': 'true',
          html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8"'
            + ' stroke-linecap="round"><path d="M12 5v14M5 12h14"/></svg>',
        }),
        el('span', { class: 'name display', text: 'Make your own' }),
      ]),
    ]));
    var cur = theme(S.display.theme);
    $('blurb').textContent = cur
      ? cur.blurb + (cur.night ? ' Turns to its night colours at sundown.' : '')
      : '';

    var chips = $('clocks');
    chips.innerHTML = '';
    var face = S.display.clock_face || '';
    CLOCKS.forEach(function (c) {
      chips.appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: c[1],
        'aria-checked': c[0] === face ? 'true' : 'false',
        onclick: function () { saveDisplay({ clock_face: c[0] }, 'change the clock'); },
      }));
    });

    var fonts = $('fonts');
    fonts.innerHTML = '';
    var font = S.display.font || '';
    FONTS.forEach(function (f) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: f[1],
        'aria-checked': f[0] === font ? 'true' : 'false',
        onclick: function () { saveDisplay({ font: f[0] }, 'change the font'); },
      });
      // Each name in its own face, so the chip is the specimen.
      if (f[0]) chip.style.fontFamily = specimen(f[0]);
      fonts.appendChild(chip);
    });

    $('anim-bg').checked = !!S.display.animated_background;

    var glass = cur && cur.surface === 'glass';
    $('wall-box').hidden = !glass;
    if (glass) refreshWallpaper();
  }

  function refreshWallpaper() {
    fetch('/api/wallpaper', { method: 'HEAD' }).then(function (r) {
      $('wall-img').hidden = !r.ok;
      $('wall-remove').hidden = !r.ok;
      if (r.ok) $('wall-img').src = '/api/wallpaper?v=' + Date.now();
    });
  }

  // ── Cards ─────────────────────────────────────────────────────────
  function editable(setting) {
    if (setting.type === 'list') {
      return Array.isArray(setting.default) && setting.default.length > 0 &&
        setting.default.every(function (v) { return typeof v === 'string'; });
    }
    var simple = ['integer', 'number', 'boolean', 'enum', 'string', 'timerange', 'beats'];
    return simple.indexOf(setting.type) >= 0;
  }

  function settingsFor(id) {
    var m = S.cards[id];
    if (!m) return [];
    return Object.keys(m.settings || {}).filter(function (k) { return editable(m.settings[k]); });
  }

  // Which cards are on this screen: the hand-placed layout's, else the
  // automatic stack minus the switched-off ones.
  function onScreen() {
    if (S.display.grid) return S.display.grid.items.map(function (i) { return i.card; });
    var off = offCards();
    return stack().filter(function (id) { return off.indexOf(id) < 0; });
  }

  // Positions and on/off live in the layout builder (/layout); here each
  // card that has something to set is a chip that opens its settings.
  function renderCards() {
    $('arrange').href = '/layout';
    var shown = onScreen();
    var ids = Object.keys(S.cards).filter(function (id) {
      var c = S.cards[id];
      return !HIDDEN_CARDS[id] && c.status === 'ready' && settingsFor(id).length;
    });
    // This screen's cards in the order it shows them; the rest by name.
    var here = shown.filter(function (id) { return ids.indexOf(id) >= 0; });
    var rest = ids.filter(function (id) { return here.indexOf(id) < 0; })
      .sort(function (a, b) { return cardName(a).localeCompare(cardName(b)); });
    fillChips($('card-list'), here, true);
    fillChips($('other-list'), rest, false);
    $('others').hidden = !rest.length;
    $('others-n').textContent = '(' + rest.length + ')';
  }

  function fillChips(list, ids, here) {
    var t = shownTheme();
    list.innerHTML = '';
    ids.forEach(function (id) {
      var dot = el('i', { 'aria-hidden': 'true' });
      dot.style.background = (t && tileColour(t, id)) || 'var(--faint)';
      list.appendChild(el('li', {}, [
        el('button', {
          type: 'button', class: 'card-chip', 'aria-haspopup': 'dialog',
          onclick: function () { openCard(id, here); },
        }, [dot, el('span', { text: cardName(id) })]),
      ]));
    });
  }

  function openCard(id, here) {
    var m = S.cards[id];
    var sheet = openSheet('card-tpl');
    var q = function (x) { return sheet.root.querySelector('#' + x); };
    q('card-h').textContent = cardName(id);
    q('card-desc').textContent = m.description || '';
    q('card-desc').hidden = !m.description;
    q('card-where').textContent = here ? ''
      : "This card is not on your current layout. Add it in Customize Layout.";
    q('card-where').hidden = here;
    q('card-done').addEventListener('click', sheet.close);
    var box = q('card-fields');
    call('/api/cards/' + encodeURIComponent(id) + '/settings').then(function (res) {
      var values = res.values || {};
      settingsFor(id).forEach(function (k) {
        var spec = m.settings[k];
        var v = values[k] !== undefined ? values[k] : spec.default;
        box.appendChild(settingField(id, k, spec, v));
      });
    }).catch(failed('load its settings'));
  }

  function saveCardSetting(id, key, value) {
    var values = {};
    values[key] = value;
    return call('/api/cards/' + encodeURIComponent(id) + '/settings', 'PUT', { values: values })
      .then(function () { toast('Saved'); return true; })
      .catch(function () { failed('save that setting')(); return false; });
  }

  function settingField(id, key, spec, value) {
    var label = spec.title || key;
    var input;
    if (spec.type === 'beats') return beatsField(id, key, spec, value);
    if (spec.type === 'boolean') {
      input = el('input', {
        type: 'checkbox', class: 'switch', role: 'switch', checked: value ? 'checked' : null,
        onchange: function (e) {
          var box = e.target;
          saveCardSetting(id, key, box.checked).then(function (ok) {
            if (!ok) box.checked = !box.checked;
          });
        },
      });
      return el('label', { class: 'field inline' }, [el('span', { text: label }), input]);
    }
    if (spec.type === 'enum') {
      input = el('select', {
        class: 'text-in',
        onchange: function (e) { saveCardSetting(id, key, e.target.value); },
      }, (spec.enum || []).map(function (o) {
        return el('option', {
          value: o, text: o.charAt(0).toUpperCase() + o.slice(1),
          selected: o === value ? 'selected' : null,
        });
      }));
    } else if (spec.type === 'timerange') {
      var parts = String(value || '').split('-');
      var from = el('input', {
        type: 'time', class: 'text-in', value: parts[0] || '', 'aria-label': label + ' from',
      });
      var to = el('input', {
        type: 'time', class: 'text-in', value: parts[1] || '', 'aria-label': label + ' to',
      });
      var save = function () {
        if (from.value && to.value) saveCardSetting(id, key, from.value + '-' + to.value);
      };
      from.addEventListener('change', save);
      to.addEventListener('change', save);
      return el('div', { class: 'field' }, [
        el('span', { text: label }),
        el('div', { class: 'span' }, [from, el('span', { text: 'to' }), to]),
      ]);
    } else if (spec.type === 'integer' || spec.type === 'number') {
      input = el('input', {
        type: 'number', class: 'text-in', inputmode: 'numeric', value: value,
        min: spec.min, max: spec.max, step: spec.type === 'integer' ? 1 : 'any',
        onchange: function (e) {
          var n = Number(e.target.value);
          if (e.target.value === '' || isNaN(n)) return;
          if (spec.min !== null && n < spec.min) n = spec.min;
          if (spec.max !== null && n > spec.max) n = spec.max;
          e.target.value = n;
          saveCardSetting(id, key, spec.type === 'integer' ? Math.round(n) : n);
        },
      });
    } else if (spec.type === 'list') {
      input = el('input', {
        type: 'text', class: 'text-in', value: (value || []).join(', '),
        onchange: function (e) {
          saveCardSetting(id, key, e.target.value.split(',').map(function (s) {
            return s.trim();
          }).filter(Boolean));
        },
      });
      label += ' (comma-separated)';
    } else {
      input = el('input', {
        type: 'text', class: 'text-in', value: value || '',
        onchange: function (e) { saveCardSetting(id, key, e.target.value.trim()); },
      });
    }
    return el('label', { class: 'field' }, [el('span', { text: label }), input]);
  }

  // The news card's beats. Every edit saves the whole list; the server
  // re-sorts the stories it already has, so the screen changes in seconds.
  function beatsField(id, key, spec, value) {
    var beats = Array.isArray(value) ? JSON.parse(JSON.stringify(value)) : [];
    var sources = spec.enum || [];
    var labels = spec.labels || {};
    var open = {};
    var box = el('div', { class: 'beats' });
    var save = function () { saveCardSetting(id, key, beats); };
    var words = function (text) {
      return text.split(/[,\n]/).map(function (w) { return w.trim(); }).filter(Boolean);
    };

    function area(text, value, rows, onsave, hint) {
      return el('label', { class: 'field' }, [
        el('span', { text: text }),
        el('textarea', {
          class: 'text-in', rows: rows, placeholder: hint || null,
          onchange: function (e) { onsave(e.target.value); save(); },
        }, [document.createTextNode(value)]),
      ]);
    }

    function render() {
      box.innerHTML = '';
      beats.forEach(function (b, i) {
        var head = el('summary', { class: b.enabled === false ? 'off' : null }, [
          el('span', { text: b.name }),
          el('small', { text: b.sources.length + ' feeds' }),
        ]);
        var feeds = el('div', { class: 'feeds', role: 'group', 'aria-label': 'Feeds' },
          sources.map(function (s) {
            return el('label', {}, [
              el('input', {
                type: 'checkbox', checked: b.sources.indexOf(s) >= 0 ? 'checked' : null,
                onchange: function (e) {
                  b.sources = e.target.checked ? b.sources.concat([s])
                    : b.sources.filter(function (x) { return x !== s; });
                  head.lastChild.textContent = b.sources.length + ' feeds';
                  save();
                },
              }),
              el('span', { text: labels[s] || s }),
            ]);
          }));
        var number = function (text, field, fallback, max) {
          return el('label', { class: 'field' }, [
            el('span', { text: text }),
            el('input', {
              type: 'number', class: 'text-in', inputmode: 'numeric', min: 1, max: max,
              value: b[field] || fallback,
              onchange: function (e) {
                var n = Math.round(Number(e.target.value));
                if (!n) return;
                b[field] = Math.min(max, Math.max(1, n));
                save();
              },
            }),
          ]);
        };
        var details = el('details', {
          class: 'beat', open: open[i] ? 'open' : null,
          ontoggle: function () { open[i] = details.open; },
        }, [head, el('div', { class: 'beat-body' }, [
          el('label', { class: 'field inline' }, [
            el('span', { text: 'Show this beat' }),
            el('input', {
              type: 'checkbox', class: 'switch', role: 'switch',
              checked: b.enabled !== false ? 'checked' : null,
              onchange: function (e) {
                b.enabled = e.target.checked;
                head.className = b.enabled ? '' : 'off';
                save();
              },
            }),
          ]),
          el('label', { class: 'field' }, [
            el('span', { text: 'Name' }),
            el('input', {
              type: 'text', class: 'text-in', value: b.name,
              onchange: function (e) {
                b.name = e.target.value.trim() || b.name;
                head.firstChild.textContent = b.name;
                save();
              },
            }),
          ]),
          el('div', { class: 'two' }, [
            number('Turns per round', 'weight', 1, 5),
            number('Oldest story (hours)', 'maxAgeHours', 24, 168),
          ]),
          area('Topics', (b.keywords || []).join(', '), 4,
            function (v) { b.keywords = words(v); },
            'Leave empty for every story from these feeds'),
          area('Leave out stories about', (b.exclude || []).join(', '), 2,
            function (v) { b.exclude = words(v); }),
          el('p', { class: 'note', text: 'Separate with commas. End a word with * to ' +
            'match its start (immigra* finds immigrant and immigration). Write it in ' +
            'capitals to match capitals only (ICE, not ice).' }),
          el('div', { class: 'field' }, [el('span', { text: 'Feeds' }), feeds]),
          area('Other RSS feeds (one address per line)',
            b.sources.filter(function (s) { return s.indexOf('https://') === 0; }).join('\n'), 2,
            function (v) {
              var known = b.sources.filter(function (s) { return sources.indexOf(s) >= 0; });
              b.sources = known.concat(words(v).filter(function (s) {
                return s.indexOf('https://') === 0;
              }));
              head.lastChild.textContent = b.sources.length + ' feeds';
            }, 'https://…'),
          el('div', { class: 'btns' }, [el('button', {
            type: 'button', class: 'pill', text: 'Remove ' + b.name,
            onclick: function () {
              if (!window.confirm('Remove the ' + b.name + ' beat?')) return;
              beats.splice(i, 1);
              open = {};
              render();
              save();
            },
          })]),
        ])]);
        box.appendChild(details);
      });
      box.appendChild(el('div', { class: 'btns' }, [el('button', {
        type: 'button', class: 'pill', text: 'Add a beat',
        onclick: function () {
          beats.push({
            name: 'New beat', enabled: true, weight: 1, maxAgeHours: 24,
            sources: [], keywords: [], exclude: [],
          });
          open[beats.length - 1] = true;
          render();
          save();
        },
      })]));
    }

    render();
    return el('div', { class: 'field' }, [el('span', { text: spec.title || key }), box]);
  }

  function photoClockSummary() {
    var pc = S.display.photo_clock || {};
    var glassMap = {
      liquid: 'Liquid glass', frosted: 'Frosted glass', crystal: 'Crystal glass', flat: 'Flat glass',
      holly: 'Red and green glass', cane: 'Candy cane glass', ice: 'Ice',
      mesh: 'Blend colours', match: 'Photo colours', opposite: 'Opposite colours',
      chrome: 'Chrome', print: 'Print ink', neon: 'Neon'
    };
    var parts = [];
    var f = S.display.night_clock_font;
    if (f) {
      var found = FONTS.filter(function (x) { return x[0] === f; })[0];
      if (found) parts.push(found[1]);
    }
    parts.push(glassMap[pc.glass] || 'Liquid glass');
    parts.push(pc.layout === 'stack' ? 'Stacked' : 'Row');
    if (pc.lights && pc.lights !== 'off') parts.push('Lights');
    if (pc.drift) parts.push('Drift');
    if (pc.weather) parts.push('Weather');
    return parts.join(' · ');
  }

  function renderPhotoClockSec() {
    var held = S.display.night_clock !== false && !!S.display.night_clock_hold;
    var isPhoto = S.display.night_clock_photo !== false;
    var badge = $('pc-status-badge');
    if (badge) {
      if (held && isPhoto) {
        badge.textContent = 'On now';
        badge.className = 'pc-status-badge on';
      } else if (held) {
        badge.textContent = 'Clock on';
        badge.className = 'pc-status-badge on';
      } else {
        badge.textContent = 'Off';
        badge.className = 'pc-status-badge';
      }
    }
    var sum = $('pc-summary-val');
    if (sum) sum.textContent = photoClockSummary();
  }

  // ── Night ─────────────────────────────────────────────────────────
  function renderScreen() {
    renderPhotoClockSec();
    var nc = S.display.night_clock !== false;
    $('nc-on').checked = nc;
    $('nc-hold').checked = !!S.display.night_clock_hold;
    if ($('nc-hold-box')) $('nc-hold-box').hidden = !nc;
    var dark = !!(S.display.blackout_start && S.display.blackout_end);
    $('night-on').checked = dark;
    $('night-span').hidden = !dark;
    $('night-from').value = S.display.blackout_start || '22:00';
    $('night-to').value = S.display.blackout_end || '06:00';
    $('peek-box').hidden = !nc;
    radioChips($('peeks'), PEEKS, S.display.peek_s || 60, function (v) {
      saveDisplay({ peek_s: v }, 'change that', true);
    });
    var dim = !!(S.display.dim_start && S.display.dim_end);
    $('dim-on').checked = dim;
    $('dim-box').hidden = !dim;
    $('dim-from').value = S.display.dim_start || '21:00';
    $('dim-to').value = S.display.dim_end || '07:00';
    $('dim-level').value = S.display.dim_level;
    $('dim-level-v').textContent = Math.round(S.display.dim_level * 100) + '%';
    $('frame-inset').value = S.display.frame_inset || 0;
    $('frame-inset-v').textContent = frameLabel(S.display.frame_inset);
  }

  // ── Timing ────────────────────────────────────────────────────────
  var PACES = [['relaxed', 'Relaxed'], ['normal', 'Normal'], ['brisk', 'Brisk']];
  var HOLDS = [[10, '10 s'], [20, '20 s'], [60, '1 min'], [300, '5 min']];
  var PEEKS = [[30, '30 s'], [60, '1 min'], [120, '2 min'], [300, '5 min']];

  /** A row of radio chips; a saved value that isn't one of them gets its own. */
  function radioChips(box, options, value, onpick) {
    if (!options.some(function (o) { return o[0] === value; })) {
      options = options.concat([[value, value + ' s']]);
    }
    box.innerHTML = '';
    options.forEach(function (o) {
      box.appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: o[1],
        'aria-checked': o[0] === value ? 'true' : 'false',
        onclick: function () { if (o[0] !== value) onpick(o[0]); },
      }));
    });
  }

  function renderTiming() {
    radioChips($('paces'), PACES, S.display.pace || 'normal', function (v) {
      saveDisplay({ pace: v }, 'change the speed', true);
    });
    radioChips($('holds'), HOLDS, S.display.photo_hold_s || 20, function (v) {
      saveDisplay({ photo_hold_s: v }, 'change the photo time', true);
    });
  }

  $('anim-bg').addEventListener('change', function (e) {
    saveDisplay({ animated_background: e.currentTarget.checked }, 'change the background');
  });
  $('nc-on').addEventListener('change', function (e) {
    var on = e.target.checked;
    if ($('nc-hold-box')) $('nc-hold-box').hidden = !on;
    // Switching the night clock off lets go of a held clock too.
    var patch = on ? { night_clock: true } : { night_clock: false, night_clock_hold: false };
    saveDisplay(patch, 'change the night clock', true);
  });
  $('nc-hold').addEventListener('change', function (e) {
    var on = e.target.checked;
    var patch = on
      ? { night_clock: true, night_clock_hold: true, night_clock_photo: true, alternate: false }
      : { night_clock_hold: false };
    saveDisplay(patch, 'change Photo Clock', true);
  });
  var openPcBtn = $('settings-open-pc');
  if (openPcBtn) {
    openPcBtn.addEventListener('click', function () {
      openClockStyle();
    });
  }
  function saveNight() {
    var on = $('night-on').checked;
    $('night-span').hidden = !on;
    var from = $('night-from').value;
    var to = $('night-to').value;
    if (on && (!from || !to)) return;
    var patch = { blackout_start: on ? from : '', blackout_end: on ? to : '' };
    saveDisplay(patch, 'save the overnight hours', true);
  }
  $('night-on').addEventListener('change', saveNight);
  $('night-from').addEventListener('change', saveNight);
  $('night-to').addEventListener('change', saveNight);
  function saveDim() {
    var on = $('dim-on').checked;
    $('dim-box').hidden = !on;
    var from = $('dim-from').value;
    var to = $('dim-to').value;
    if (on && (!from || !to)) return;
    saveDisplay({ dim_start: on ? from : '', dim_end: on ? to : '' }, 'save the dimming', true);
  }
  $('dim-on').addEventListener('change', saveDim);
  $('dim-from').addEventListener('change', saveDim);
  $('dim-to').addEventListener('change', saveDim);
  $('dim-level').addEventListener('input', function (e) {
    $('dim-level-v').textContent = Math.round(e.target.value * 100) + '%';
  });
  $('dim-level').addEventListener('change', function (e) {
    saveDisplay({ dim_level: Number(e.target.value) }, 'change the dimming', true);
  });
  function frameLabel(v) {
    return Number(v) ? v + '% margin' : 'None';
  }
  $('frame-inset').addEventListener('input', function (e) {
    $('frame-inset-v').textContent = frameLabel(e.target.value);
  });
  $('frame-inset').addEventListener('change', function (e) {
    saveDisplay({ frame_inset: Number(e.target.value) }, 'change the frame', true);
  });

  // ── Saving ────────────────────────────────────────────────────────
  function refreshView() {
    return call('/api/view?touch=false')
      .then(function (v) { S.view = v; });
  }
  function renderAll() {
    paint();
    renderMini();
    renderHome();
    renderLook();
    renderCards();
    renderScreen();
    renderTiming();
    renderThisScreen();
  }
  // A save that fails redraws from the last saved state, so a switch or
  // chip never shows something the screen isn't doing.
  function undoFailed(what) {
    var say = failed(what);
    return function () { renderAll(); say(); };
  }
  function saveDisplay(patch, what, quietly) {
    var prev = Object.assign({}, S.display);
    Object.assign(S.display, patch);
    renderAll();
    return call('/api/display', 'PATCH', patch)
      .then(function (d) { S.display = d; return refreshView(); })
      .then(function () {
        renderAll();
        if (quietly) toast('Saved');
      })
      .catch(function (err) {
        S.display = prev;
        renderAll();
        undoFailed(what)(err);
      });
  }

  $('wall-file').addEventListener('change', function () {
    var file = this.files && this.files[0];
    if (!file) return;
    $('wall-pick').classList.add('busy');
    var fd = new FormData();
    fd.append('file', file);
    fetch('/api/wallpaper', { method: 'PUT', body: fd })
      .then(function (r) {
        if (!r.ok) throw new Error();
        refreshWallpaper();
        toast('Background changed');
      })
      .catch(failed('use that picture'))
      .finally(function () {
        $('wall-pick').classList.remove('busy');
        $('wall-file').value = '';
      });
  });
  $('wall-remove').addEventListener('click', function () {
    fetch('/api/wallpaper', { method: 'DELETE' })
      .then(function (r) { if (r.ok) { refreshWallpaper(); toast('Background removed'); } })
      .catch(failed('remove the background'));
  });

  // ── Sheets ────────────────────────────────────────────────────────
  var lastFocus = null;
  function openSheet(tplId, onClose) {
    lastFocus = document.activeElement;
    var scrim = $(tplId).content.firstElementChild.cloneNode(true);
    document.body.appendChild(scrim);
    document.body.style.overflow = 'hidden';
    var closed = false;
    function close() {
      if (closed) return;
      closed = true;
      if (onClose) onClose();
      document.body.style.overflow = '';
      document.removeEventListener('keydown', onKey);
      if (lastFocus) lastFocus.focus();
      if (REDUCED.matches) return scrim.remove();
      scrim.classList.add('closing');
      setTimeout(function () { scrim.remove(); }, 190);
    }
    function onKey(e) { if (e.key === 'Escape') close(); }
    document.addEventListener('keydown', onKey);
    scrim.addEventListener('click', function (e) { if (e.target === scrim) close(); });
    return { root: scrim, close: close };
  }

  var RESTARTS = {
    display: {
      title: 'Restart the display?', path: '/api/control/restart-display',
      done: 'Restarting display…',
      after: 'The screen will reload and return in about 20 seconds.',
    },
    system: {
      title: 'Reboot display device?', path: '/api/control/restart-system',
      done: 'Rebooting device…',
      after: 'The device is rebooting. It will be back online in 1-2 minutes.',
    },
    update: {
      title: 'Install software update?', path: '/api/control/update',
      done: 'Updating software…',
      after: 'The update is in progress. The display will show update progress and restart automatically.',
    },
  };

  function openPin(kind) {
    var job = RESTARTS[kind];
    var sheet = openSheet('pin-tpl');
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var entered = '';
    var busy = false;
    q('pin-h').textContent = job.title;
    q('pin-lede').textContent = S.pinRequired
      ? 'Enter your PIN to continue.'
      : 'No PIN is configured. Tap Confirm to continue.';
    var dots = q('pin-dots');
    var pad = q('pin-pad');
    var msg = q('pin-msg');
    var go = q('pin-go');

    function show() {
      Array.prototype.forEach.call(dots.children, function (d, i) {
        d.classList.toggle('on', i < entered.length);
      });
    }
    function finished() {
      q('pin-h').textContent = job.done;
      q('pin-lede').textContent = job.after;
      dots.hidden = true;
      pad.hidden = true;
      go.hidden = true;
      msg.textContent = '';
      q('pin-cancel').textContent = 'Done';
      q('pin-cancel').focus();
    }
    function send(pin) {
      busy = true;
      msg.textContent = 'Checking…';
      var headers = pin ? { 'x-control-pin': pin } : {};
      fetch(job.path, { method: 'POST', headers: headers })
        .then(function (r) {
          if (r.ok) return finished();
          entered = '';
          show();
          if (r.status === 403) {
            msg.textContent = "That PIN didn't work. Try again.";
            dots.classList.remove('wrong');
            void dots.offsetWidth;
            dots.classList.add('wrong');
          } else if (r.status === 429) {
            msg.textContent = 'Too many tries. Wait a minute, then try again.';
          } else {
            msg.textContent = "The screen didn't respond to the restart (" + r.status + ').';
          }
        })
        .catch(function () { msg.textContent = 'No connection. Check the Wi-Fi and try again.'; })
        .finally(function () { busy = false; });
    }
    function press(d) {
      if (busy) return;
      if (d === 'back') { entered = entered.slice(0, -1); show(); return; }
      if (entered.length >= 6) return;
      entered += d;
      msg.textContent = '';
      show();
      if (entered.length === 6) send(entered);
    }

    if (S.pinRequired) {
      ['1', '2', '3', '4', '5', '6', '7', '8', '9', '', '0', 'back'].forEach(function (d) {
        if (!d) { pad.appendChild(el('span')); return; }
        pad.appendChild(el('button', {
          type: 'button', class: 'key' + (d === 'back' ? ' plain' : ''),
          text: d === 'back' ? 'Delete' : d,
          onclick: function () { press(d); },
        }));
      });
      sheet.root.addEventListener('keydown', function (e) {
        if (/^[0-9]$/.test(e.key)) press(e.key);
        else if (e.key === 'Backspace') press('back');
      });
      pad.querySelector('.key').focus();
    } else {
      dots.hidden = true;
      pad.hidden = true;
      go.hidden = false;
      go.textContent = kind === 'display' ? 'Restart display'
        : kind === 'update' ? 'Install software update'
        : 'Reboot display device';
      go.addEventListener('click', function () { if (!busy) send(''); });
      go.focus();
    }
    q('pin-cancel').addEventListener('click', sheet.close);
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-restart]'), function (b) {
    b.addEventListener('click', function () { openPin(b.getAttribute('data-restart')); });
  });

  // ── Theme maker ───────────────────────────────────────────────────
  var WELLS = [
    ['stage', 'Background', 'Behind everything'],
    ['accent', 'Highlight', 'Timers, progress bars, and accents'],
    ['weather', 'Primary cards', 'Weather, calendar, and main cards'],
    ['clock', 'Clock cards', 'Clock face and forecast cards'],
    ['affirmation', 'Quote cards', 'Quotes and camera cards'],
  ];
  // Same rule as the server (themes.ink_for): light or dark writing,
  // whichever stands out more.
  function lum(hex) {
    return rgb(hex).map(function (c) {
      var v = c / 255;
      return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    }).reduce(function (a, v, i) { return a + v * [0.2126, 0.7152, 0.0722][i]; }, 0);
  }
  function inkFor(hexes) {
    var l = hexes.reduce(function (a, h) { return a + lum(h); }, 0) / hexes.length;
    return (l + 0.05) / (lum('#221d1a') + 0.05) > (lum('#f7f2ea') + 0.05) / (l + 0.05)
      ? '#221d1a' : '#f7f2ea';
  }

  function contrast(a, b) {
    var la = lum(a);
    var lb = lum(b);
    return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
  }
  function mix(hex, to, t) {
    var a = rgb(hex);
    var b = rgb(to);
    return '#' + a.map(function (v, i) {
      return ('0' + Math.round(v + (b[i] - v) * t).toString(16)).slice(-2);
    }).join('');
  }
  // The same hue, lightened or darkened (whichever needs less) just enough
  // that ratioOf(hex) clears min.
  function readable(hex, ratioOf, min) {
    if (ratioOf(hex) >= min) return hex;
    for (var i = 1; i <= 100; i++) {
      var up = mix(hex, '#ffffff', i / 100);
      var down = mix(hex, '#000000', i / 100);
      var ru = ratioOf(up);
      var rd = ratioOf(down);
      if (ru >= min || rd >= min) return ru >= rd ? up : down;
    }
    return hex;
  }
  function hsvHex(h, s, v) {
    function f(n) {
      var k = (n + h / 60) % 6;
      return v - v * s * Math.max(0, Math.min(k, 4 - k, 1));
    }
    return '#' + [f(5), f(3), f(1)].map(function (x) {
      return ('0' + Math.round(x * 255).toString(16)).slice(-2);
    }).join('');
  }
  function hexHsv(hex) {
    var c = rgb(hex).map(function (x) { return x / 255; });
    var max = Math.max(c[0], c[1], c[2]);
    var d = max - Math.min(c[0], c[1], c[2]);
    var h = 0;
    if (d) {
      if (max === c[0]) h = ((c[1] - c[2]) / d + 6) % 6;
      else if (max === c[1]) h = (c[2] - c[0]) / d + 2;
      else h = (c[0] - c[1]) / d + 4;
    }
    return { h: h * 60, s: max ? d / max : 0, v: max };
  }

  // ── Colour wheel ──────────────────────────────────────────────────
  // Hue round the disc, saturation out from the middle, brightness on the
  // slider (drawn as a black veil over the disc: in HSV, dimming is just
  // scaling). "Keep it readable" nudges the pick lighter or darker until
  // o.ratioOf(hex) clears o.min; the knob stays where the finger left it.
  // o.free: any colour goes (a tint, say), so no guard.
  function colourWheel(o) {
    var hsv = hexHsv(o.value);
    var guard = !o.free;
    var size = 520; // canvas pixels; drawn once
    var canvas = el('canvas', { width: size, height: size });
    var dim = el('div', { class: 'cw-dim' });
    var knob = el('div', { class: 'cw-knob' });
    var disc = el('div', {
      class: 'cw-disc', tabindex: '0', role: 'application',
      'aria-label': 'Colour wheel. Arrow keys: left and right turn the colour, '
        + 'up and down make it stronger or softer.',
    }, [canvas, dim, knob]);
    var slider = el('input', {
      class: 'cw-v', type: 'range', min: '0', max: '100', 'aria-label': 'Brightness',
    });
    var hexIn = el('input', {
      class: 'text-in', maxlength: '7', autocomplete: 'off', spellcheck: 'false',
      'aria-label': 'Colour code',
    });
    var out = el('div', { class: 'cw-out' });
    var note = el('small');
    var sw = el('input', {
      type: 'checkbox', class: 'switch', role: 'switch', checked: 'checked',
      'aria-label': 'Keep it readable',
    });
    var node = el('div', { class: 'cw' }, [
      disc, slider,
      el('div', { class: 'cw-row' }, [out, hexIn]),
      o.free ? null : el('label', { class: 'cw-guard' }, [
        el('span', {}, [document.createTextNode('Keep it readable'), note]), sw,
      ]),
    ]);

    var ctx = canvas.getContext('2d');
    var img = ctx.createImageData(size, size);
    var r0 = size / 2;
    for (var y = 0; y < size; y++) {
      for (var x = 0; x < size; x++) {
        var dx = x - r0 + 0.5;
        var dy = y - r0 + 0.5;
        var r = Math.sqrt(dx * dx + dy * dy) / r0;
        if (r > 1.01) continue;
        var c = rgb(hsvHex((Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360, Math.min(r, 1), 1));
        var i = (y * size + x) * 4;
        img.data[i] = c[0]; img.data[i + 1] = c[1]; img.data[i + 2] = c[2];
        img.data[i + 3] = r > 1 ? Math.round((1.01 - r) * 100 * 255) : 255;
      }
    }
    ctx.putImageData(img, 0, 0);

    function picked() { return hsvHex(hsv.h, hsv.s, hsv.v); }
    function shown() { return guard ? readable(picked(), o.ratioOf, o.min) : picked(); }
    function draw(fromText) {
      var a = hsv.h * Math.PI / 180;
      knob.style.left = (50 + 50 * hsv.s * Math.cos(a)) + '%';
      knob.style.top = (50 + 50 * hsv.s * Math.sin(a)) + '%';
      knob.style.background = picked();
      dim.style.opacity = String(1 - hsv.v);
      slider.value = String(Math.round(hsv.v * 100));
      slider.style.background = 'linear-gradient(to right, #000, ' + hsvHex(hsv.h, hsv.s, 1) + ')';
      var hex = shown();
      out.style.background = hex;
      if (!fromText) hexIn.value = hex.toUpperCase();
      if (o.free) return hex;
      var ratio = o.ratioOf(hex);
      var text = ratio.toFixed(1) + ':1 ' + o.against;
      if (hex !== picked()) {
        text += lum(hex) > lum(picked()) ? ' · lightened to read' : ' · darkened to read';
      } else if (ratio < o.min) {
        text += ' · hard to read';
      }
      note.textContent = text;
      note.className = ratio < o.min ? 'low' : '';
      return hex;
    }
    function changed(fromText) { o.onInput(draw(fromText)); }

    function pointAt(e) {
      var b = disc.getBoundingClientRect();
      var dx = e.clientX - b.left - b.width / 2;
      var dy = e.clientY - b.top - b.height / 2;
      hsv.h = (Math.atan2(dy, dx) * 180 / Math.PI + 360) % 360;
      hsv.s = Math.min(1, Math.sqrt(dx * dx + dy * dy) / (b.width / 2));
      if (hsv.v < 0.15) hsv.v = 1; // a pick in the dark would show nothing
      changed();
    }
    disc.addEventListener('pointerdown', function (e) {
      disc.setPointerCapture(e.pointerId);
      pointAt(e);
    });
    disc.addEventListener('pointermove', function (e) {
      if (disc.hasPointerCapture(e.pointerId)) pointAt(e);
    });
    disc.addEventListener('keydown', function (e) {
      var k = e.key;
      if (k === 'ArrowLeft') hsv.h = (hsv.h + 355) % 360;
      else if (k === 'ArrowRight') hsv.h = (hsv.h + 5) % 360;
      else if (k === 'ArrowUp') hsv.s = Math.min(1, hsv.s + 0.05);
      else if (k === 'ArrowDown') hsv.s = Math.max(0, hsv.s - 0.05);
      else return;
      e.preventDefault();
      changed();
    });
    slider.addEventListener('input', function () {
      hsv.v = Number(slider.value) / 100;
      changed();
    });
    hexIn.addEventListener('input', function () {
      var v = hexIn.value.trim();
      if (v.charAt(0) !== '#') v = '#' + v;
      if (!/^#[0-9a-fA-F]{6}$/.test(v)) return;
      hsv = hexHsv(v);
      changed(true);
    });
    hexIn.addEventListener('blur', function () { draw(); });
    sw.addEventListener('change', function () {
      guard = sw.checked;
      changed();
    });
    draw();
    return { node: node, value: shown, redraw: draw };
  }

  function openMaker(editing) {
    var sheet = openSheet('theme-tpl');
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var c = makerColours(editing || shownTheme() || {}, editing);
    var inUse = editing && (editing.name === S.display.theme);
    q('theme-h').textContent = editing ? 'Edit ' + editing.label : 'Make a theme';
    q('mk-name').value = editing ? editing.label : 'My theme';
    q('mk-save').textContent = editing ? 'Save changes' : 'Save theme';
    if (editing) {
      q('mk-delete').hidden = !!inUse;
      if (inUse) {
        q('mk-note').hidden = false;
        q('mk-note').textContent = 'To delete this theme, pick a different one first.';
      }
    }

    function draw() { drawMaker(q('mk-preview'), c); }
    var wells = { open: null, wheels: [] }; // open: { well, holder } of the wheel showing
    WELLS.forEach(function (w) { addWell(q('mk-wells'), w, c, wells, draw); });
    FONTS.forEach(function (f) { addFontChip(q('mk-fonts'), f, c, draw); });
    draw();

    q('mk-cancel').addEventListener('click', sheet.close);
    q('mk-save').addEventListener('click', function () { saveMaker(q, sheet, c, editing, inUse); });
    q('mk-delete').addEventListener('click', function () { deleteTheme(sheet, editing); });
  }

  // The maker's colours and font, starting from `from` (the theme being
  // edited, else the one on the screen); only an edited theme keeps its font.
  function makerColours(from, editing) {
    return {
      stage: from.stage || '#1b1713',
      accent: from.accent || '#e7a34a',
      weather: (from.cards && from.cards.weather) || '#3a3732',
      clock: (from.cards && from.cards.clock) || '#282622',
      affirmation: (from.cards && from.cards.affirmation) || '#645e54',
      font: (editing && editing.font) || '',
    };
  }

  function drawMaker(p, c) {
    p.style.fontFamily = c.font ? specimen(c.font) : '';
    p.querySelector('.hello').style.fontFamily = p.style.fontFamily;
    p.style.background = c.stage;
    p.style.color = inkFor([c.stage]);
    p.querySelector('i').style.background = c.accent;
    var onCard = inkFor([c.weather, c.clock, c.affirmation]);
    Array.prototype.forEach.call(p.querySelectorAll('b'), function (b) {
      b.style.background = c[b.getAttribute('data-slot')];
      b.style.color = onCard;
    });
  }

  // What each colour has to stay readable against: its own writing (the
  // ink is picked from it), or, for the highlight, the background.
  function cardInk(c, slot, hex) {
    return inkFor(['weather', 'clock', 'affirmation'].map(function (k) {
      return k === slot ? hex : c[k];
    }));
  }
  function wellRatio(c, slot) {
    if (slot === 'accent') return function (h) { return contrast(h, c.stage); };
    if (slot === 'stage') return function (h) { return contrast(h, inkFor([h])); };
    return function (h) { return contrast(h, cardInk(c, slot, h)); };
  }

  // One colour well (`w`: slot, name, what it colours) and the wheel it
  // opens, one wheel open at a time.
  function addWell(box, w, c, wells, draw) {
    var slot = w[0];
    var swatch = el('span', { class: 'swatch' });
    swatch.style.background = c[slot];
    var well = el('button', {
      type: 'button', class: 'well', 'aria-expanded': 'false',
    }, [el('span', {}, [document.createTextNode(w[1]), el('small', { text: w[2] })]), swatch]);
    var holder = el('div', { class: 'well-wheel', hidden: 'hidden' });
    var wheel = null;
    well.addEventListener('click', function () {
      var was = wells.open && wells.open.well === well;
      if (wells.open) {
        wells.open.holder.hidden = true;
        wells.open.well.setAttribute('aria-expanded', 'false');
        wells.open = null;
      }
      if (was) return;
      if (!wheel) {
        wheel = colourWheel({
          value: c[slot],
          min: slot === 'accent' ? 3 : 4.5,
          against: slot === 'accent' ? 'on the background' : 'with its writing',
          ratioOf: wellRatio(c, slot),
          onInput: function (hex) {
            c[slot] = hex;
            swatch.style.background = hex;
            draw();
            // The highlight is judged against the background.
            wells.wheels.forEach(function (x) { if (x !== wheel) x.redraw(); });
          },
        });
        wells.wheels.push(wheel);
        holder.appendChild(wheel.node);
      }
      wheel.redraw();
      holder.hidden = false;
      well.setAttribute('aria-expanded', 'true');
      wells.open = { well: well, holder: holder };
    });
    box.appendChild(well);
    box.appendChild(holder);
  }

  function addFontChip(box, f, c, draw) {
    var chip = el('button', {
      type: 'button', class: 'chip', role: 'radio',
      text: f[0] ? f[1] : 'The usual',
      'aria-checked': f[0] === c.font ? 'true' : 'false',
      onclick: function () {
        c.font = f[0];
        Array.prototype.forEach.call(box.children, function (b) {
          b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
        });
        draw();
      },
    });
    if (f[0]) chip.style.fontFamily = specimen(f[0]);
    box.appendChild(chip);
  }

  function saveMaker(q, sheet, c, editing, inUse) {
    var label = q('mk-name').value.trim();
    if (!label) { q('mk-name').focus(); toast('Give your theme a name'); return; }
    var body = Object.assign({ label: label }, c);
    var saving = editing
      ? call('/api/themes/custom/' + encodeURIComponent(editing.name), 'PUT', body)
      : call('/api/themes/custom', 'POST', body);
    saving.then(function (t) {
      sheet.close();
      return call('/api/themes').then(function (list) {
        S.themes = list.themes;
        // A screen-wide font would hide the one this theme comes with;
        // having just picked it here, you'd want to see it.
        var showFont = c.font && S.display.font;
        if (editing && !(inUse && showFont)) { renderAll(); toast('Saved'); return null; }
        var patch = { theme: t.name };
        if (showFont) patch.font = '';
        toast(editing ? 'Saved, in ' + fontName(c.font) : label + ' is on the screen');
        return saveDisplay(patch, 'use your theme');
      });
    }).catch(failed('save your theme'));
  }

  function deleteTheme(sheet, editing) {
    if (!confirm('Delete ' + editing.label + "? This can't be undone.")) return;
    call('/api/themes/custom/' + encodeURIComponent(editing.name), 'DELETE')
      .then(function () { return call('/api/themes'); })
      .then(function (list) {
        S.themes = list.themes;
        sheet.close();
        renderAll();
        toast(editing.label + ' deleted');
      })
      .catch(failed('delete the theme'));
  }

  // ── Pages & Navigation ─────────────────────────────────────────────
  var PAGES = ['home', 'alarms', 'recipes', 'themes', 'photos', 'settings', 'device'];
  var TAB_ORDER = ['themes', 'settings', 'photos', 'alarms', 'recipes', 'device'];
  var current = null;
  var fromHome = false;
  var tabScrolls = {};

  function updateTabs(name) {
    var tabMap = {
      'themes': 'tab-themes',
      'settings': 'tab-settings',
      'photos': 'tab-photos',
      'alarms': 'tab-alarms',
      'recipes': 'tab-recipes',
      'device': 'tab-device'
    };
    var activeId = tabMap[name] || 'tab-themes';
    var tabs = document.querySelectorAll('.bottom-tab-bar .tab-item');
    for (var i = 0; i < tabs.length; i++) {
      var tab = tabs[i];
      var isActive = tab.id === activeId;
      tab.classList.toggle('active', isActive);
      tab.setAttribute('aria-selected', isActive ? 'true' : 'false');
    }
  }

  function route() {
    var rawName = location.hash.slice(1);
    var openClock = rawName === 'photo-clock' || rawName === 'clock';
    var name = openClock ? 'settings' : rawName;
    if (!name || name === 'home' || PAGES.indexOf(name) < 0) name = 'themes';
    if (name === current) {
      updateTabs(name);
      if (openClock) setTimeout(openClockStyle, 100);
      return;
    }
    var first = current === null;
    var prevIdx = current ? TAB_ORDER.indexOf(current) : -1;
    var nextIdx = TAB_ORDER.indexOf(name);
    var back = prevIdx >= 0 && nextIdx < prevIdx;
    if (current) tabScrolls[current] = window.scrollY;
    fromHome = current === 'home' && !back;
    current = name;

    function swap() {
      PAGES.forEach(function (p) {
        var page = $('page-' + p);
        if (page) page.hidden = p !== name;
      });
      var targetScroll = tabScrolls[name] || 0;
      window.scrollTo(0, targetScroll);
      if (!back) {
        var h = document.querySelector('#page-' + name + ' h2');
        if (h) h.focus({ preventScroll: true });
      }
      updateTabs(name);
      if (openClock) setTimeout(openClockStyle, 150);
    }
    if (first || REDUCED.matches) swap();
    else if (document.startViewTransition) {
      document.documentElement.dataset.nav = back ? 'back' : 'fwd';
      document.startViewTransition(swap);
    } else {
      swap();
      var page = $('page-' + name);
      if (page) {
        page.classList.remove('in-fwd', 'in-back');
        void page.offsetWidth; // restart the animation
        page.classList.add(back ? 'in-back' : 'in-fwd');
      }
    }
    if (name === 'device') startHealth(); else stopHealth();
    if (name === 'alarms') startAlarms(); else stopAlarms();
    if (name === 'recipes') startRecipes();
    if (name === 'settings') syncJump();
  }
  window.addEventListener('hashchange', route);

  // Phones: the header sticks with only its mode row showing (CSS
  // --header-tuck); --pinned is what stays on screen, for scroll targets.
  function tuckHeader() {
    var head = $('stage-header');
    var modes = head && head.querySelector('.stage-modes');
    if (!modes) return;
    var pad = parseFloat(getComputedStyle(head).paddingTop) || 0;
    // Leave the gap above the row (10px), plus any notch padding, showing.
    var tuck = Math.max(0, modes.offsetTop - 6 - Math.max(0, pad - 12));
    var root = document.documentElement.style;
    root.setProperty('--header-tuck', -tuck + 'px');
    var phone = window.matchMedia('(max-width: 767px)').matches;
    root.setProperty('--pinned', (phone ? head.offsetHeight - tuck : 0) + 'px');
  }
  if (window.ResizeObserver) new ResizeObserver(tuckHeader).observe($('stage-header'));
  window.addEventListener('resize', tuckHeader);
  tuckHeader();

  $('jump').addEventListener('click', function (e) {
    var b = e.target.closest('button[data-to]');
    var to = b && $(b.dataset.to);
    if (to) to.scrollIntoView({ behavior: REDUCED.matches ? 'auto' : 'smooth', block: 'start' });
  });
  function syncJump() {
    document.querySelectorAll('#jump button').forEach(function (b) {
      var to = $(b.dataset.to);
      b.hidden = !to || to.hidden;
    });
  }

  var tabElements = document.querySelectorAll('.bottom-tab-bar .tab-item');
  for (var ti = 0; ti < tabElements.length; ti++) {
    tabElements[ti].addEventListener('click', function (e) {
      var href = this.getAttribute('href');
      var tName = href ? href.slice(1) : '';
      if (tName && tName === current) {
        e.preventDefault();
        window.scrollTo({ top: 0, behavior: 'smooth' });
      }
    });
  }

  function renderHome() {
    var t = theme(S.display.theme);
    if ($('stage-screen-name')) $('stage-screen-name').textContent = S.display.name || 'Your screen';
    document.title = (S.display.name || 'Your screen') + ' · Companion';
    $('hub-theme').textContent = t ? t.label : '';
    var dots = $('hub-dots');
    dots.innerHTML = '';
    if (t) {
      ['weather', 'clock', 'affirmation'].forEach(function (k) {
        var i = el('i');
        i.style.background = (t.cards && t.cards[k]) || t.accent;
        dots.appendChild(i);
      });
    }
    var held = S.display.night_clock !== false && !!S.display.night_clock_hold;
    var isPhoto = S.display.night_clock_photo !== false;
    var qClock = $('q-clock');
    if (qClock) {
      qClock.setAttribute('aria-pressed', held ? 'true' : 'false');
      var label = $('q-clock-label');
      if (label) label.textContent = isPhoto ? 'Photo Clock' : 'Clock';
    }
    $('q-alt').setAttribute('aria-pressed', S.display.alternate && !held ? 'true' : 'false');
    if ($('q-round')) {
      $('q-round').setAttribute('aria-pressed', S.display.shape === 'circle' ? 'true' : 'false');
    }
    $('hub-settings').textContent = settingsSummary();
  }

  // The Settings tile says what's set, the way Themes names the theme.
  function settingsSummary() {
    var s = S.display;
    var bits = [];
    if (s.night_clock_hold && s.night_clock !== false) {
      bits.push(s.night_clock_photo !== false ? 'Photo Clock active' : 'Clock active');
    } else if (s.alternate) {
      bits.push('Cycling views');
    } else if (s.night_clock !== false) {
      bits.push('Night clock on');
    }
    if (s.blackout_start && s.blackout_end) {
      bits.push('Sleep ' + shortTime(s.blackout_start) + '–' + shortTime(s.blackout_end));
    } else if (s.dim_start && s.dim_end) {
      bits.push('Dims ' + shortTime(s.dim_start));
    }
    return bits.length ? bits.join(' · ') : 'Layout, cards & night schedule';
  }
  function shortTime(hhmm) {
    var p = hhmm.split(':');
    var h = Number(p[0]);
    var m = Number(p[1]);
    return (h % 12 || 12) + (m ? ':' + pad2(m) : '') + (h < 12 ? ' am' : ' pm');
  }

  $('q-clock').addEventListener('click', function () {
    var held = this.getAttribute('aria-pressed') === 'true';
    if (held) {
      openClockStyle();
    } else {
      var patch = { night_clock: true, night_clock_hold: true, night_clock_photo: true, alternate: false };
      saveDisplay(patch, 'show Photo Clock')
        .then(function () {
          if (!S.display.night_clock_hold) return;
          toast('Photo Clock active');
          openClockStyle();
        });
    }
  });

  // Alternate: the Photo Clock for a minute, then the cards for 30 s, with a
  // 2 s handoff between them (web Alternate). Lets go of Clock only.
  $('q-alt').addEventListener('click', function () {
    var on = this.getAttribute('aria-pressed') !== 'true';
    var patch = { alternate: on };
    if (on) patch.night_clock_hold = false;
    saveDisplay(patch, 'change the screen')
      .then(function () {
        if (!!S.display.alternate !== on) return; // didn't save
        toast(on ? 'Cycling views' : 'Showing cards');
      });
  });

  // Round or rectangular in one tap: the dashboard's shape (circle mode) and
  // the Photo Clock's face (glass hands in a disc, or glass digits) together,
  // so whichever the screen is showing changes. Settings still sets each
  // on its own.
  $('q-round').addEventListener('click', function () {
    var round = this.getAttribute('aria-pressed') !== 'true';
    var pc = Object.assign({}, S.display.photo_clock || {}, { face: round ? 'hands' : 'digits' });
    saveDisplay({ shape: round ? 'circle' : 'rect', photo_clock: pc }, 'change the shape')
      .then(function () {
        if ((S.display.shape === 'circle') !== round) return; // didn't save
        toast(round ? 'Round screen layout' : 'Rectangular layout');
      });
  });

  // The lone clock's face and colour. Saved as you go (a short wait while a
  // finger is still on the wheel), so the screen follows along.
  var CLOCK_PINK = '#f6cfdc';
  var CLOCK_SERIF = '"Cormorant Garamond", "Cormorant", Georgia, serif';
  var CLOCK_PHOTO = 'Roboto, system-ui, sans-serif';
  function openClockStyle() {
    var sheet = openSheet('clock-tpl');
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var font = S.display.night_clock_font || '';
    var colour = S.display.night_clock_color || CLOCK_PINK;
    var timer = null;
    var firstChip = null;
    function save() {
      clearTimeout(timer);
      timer = setTimeout(function () {
        timer = null;
        saveDisplay({
          night_clock_font: font,
          night_clock_color: colour.toLowerCase() === CLOCK_PINK ? '' : colour,
        }, 'change the clock');
      }, 350);
    }
    function preview() {
      var p = q('ck-preview');
      var now = new Date();
      var h = now.getHours() % 12 || 12;
      p.textContent = h + ':' + ('0' + now.getMinutes()).slice(-2);
      // Photos: '' is the screen's own photo clock face, in white glass.
      p.style.fontFamily = font ? specimen(font) : photo ? CLOCK_PHOTO : CLOCK_SERIF;
      p.style.color = !photo ? colour : /^#/.test(tint) ? tint : '#fff';
    }
    [['', 'Thin serif']].concat(FONTS.slice(1)).forEach(function (f) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: f[1],
        'aria-checked': f[0] === font ? 'true' : 'false',
        onclick: function () {
          font = f[0];
          Array.prototype.forEach.call(q('ck-fonts').children, function (b) {
            b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
          });
          preview();
          save();
        },
      });
      chip.style.fontFamily = f[0] ? specimen(f[0]) : CLOCK_SERIF;
      q('ck-fonts').appendChild(chip);
      if (!f[0]) firstChip = chip;
    });
    q('ck-wheel').appendChild(colourWheel({
      value: colour,
      min: 4.5,
      against: 'on black',
      ratioOf: function (hex) { return contrast(hex, '#000000'); },
      onInput: function (hex) { colour = hex; preview(); save(); },
    }).node);
    // The Photo Clock's glass: clear, each photo's own colour (worked out
    // on the server), or one picked here.
    var tint = S.display.night_clock_tint || '';
    var tintPick = /^#/.test(tint) ? tint : '#7fb4ff';
    var tintTimer = null;
    function saveTint() {
      clearTimeout(tintTimer);
      tintTimer = setTimeout(function () {
        saveDisplay({ night_clock_tint: tint }, 'change the tint');
      }, 350);
    }
    function showTint() {
      var mode = /^#/.test(tint) ? 'pick' : tint;
      Array.prototype.forEach.call(q('ck-tints').children, function (b) {
        b.setAttribute('aria-checked', b.dataset.mode === mode ? 'true' : 'false');
      });
      q('ck-tint-wheel').hidden = mode !== 'pick';
      preview();
    }
    [['', 'Clear'], ['auto', 'Match photo'], ['pick', 'Custom color']].forEach(function (t) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: t[1],
        onclick: function () {
          tint = t[0] === 'pick' ? tintPick : t[0];
          showTint();
          saveTint();
        },
      });
      chip.dataset.mode = t[0];
      q('ck-tints').appendChild(chip);
    });
    q('ck-tint-wheel').appendChild(colourWheel({
      value: tintPick,
      free: true,
      onInput: function (hex) { tint = tintPick = hex; preview(); saveTint(); },
    }).node);

    // The Photo Clock's glass and display enhancements. The whole photo_clock is
    // sent each time; fields this page doesn't show keep their values.
    var pc = Object.assign(
      {
        font: 'roboto',
        size: 'l',
        glass: 'liquid',
        opacity: 0.45,
        depth: true,
        date: true,
        layout: 'row',
        drift: false,
        transition: 'swipe',
        whisper: false,
        weather: false,
        grain: 0.0,
        lights: 'off',
      },
      S.display.photo_clock || {}
    );
    var pcTimer = null;
    function savePhotoClock() {
      clearTimeout(pcTimer);
      pcTimer = setTimeout(function () {
        saveDisplay({ photo_clock: pc }, 'change the photo clock');
      }, 350);
    }
    // Glass, the Christmas glass and the photo-colour looks are one setting
    // in three rows of chips.
    [
      ['ck-glass', [['liquid', 'Liquid'], ['frosted', 'Frosted'], ['crystal', 'Crystal'],
        ['flat', 'Flat']]],
      ['ck-xmas', [['holly', 'Red and green'], ['cane', 'Candy cane'], ['ice', 'Ice']]],
      ['ck-ink', [['mesh', 'Blend'], ['match', 'Photo'], ['opposite', 'Opposite'],
        ['chrome', 'Chrome'], ['print', 'Print'], ['neon', 'Neon']]],
    ].forEach(function (row) {
      row[1].forEach(function (g) {
        var chip = el('button', {
          type: 'button', class: 'chip', role: 'radio', text: g[1],
          'aria-checked': g[0] === pc.glass ? 'true' : 'false',
          'data-glass': g[0],
          onclick: function () {
            pc.glass = g[0];
            ['ck-glass', 'ck-xmas', 'ck-ink'].forEach(function (id) {
              Array.prototype.forEach.call(q(id).children, function (b) {
                b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
              });
            });
            savePhotoClock();
          },
        });
        q(row[0]).appendChild(chip);
      });
    });
    var opacity = q('ck-opacity');
    function showOpacity() {
      q('ck-opacity-out').textContent = Math.round(pc.opacity * 100) + '%';
    }
    opacity.value = String(pc.opacity);
    opacity.addEventListener('input', function () {
      pc.opacity = Number(opacity.value);
      showOpacity();
      savePhotoClock();
    });
    showOpacity();

    [['row', 'Row'], ['stack', 'Stacked']].forEach(function (l) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: l[1],
        'aria-checked': l[0] === (pc.layout || 'row') ? 'true' : 'false',
        onclick: function () {
          pc.layout = l[0];
          Array.prototype.forEach.call(q('ck-layout').children, function (b) {
            b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
          });
          savePhotoClock();
        },
      });
      q('ck-layout').appendChild(chip);
    });

    [['off', 'Off'], ['c9', 'Big bulbs'], ['fairy', 'Fairy lights'], ['garland', 'Garland']].forEach(function (li) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: li[1],
        'aria-checked': li[0] === (pc.lights || 'off') ? 'true' : 'false',
        onclick: function () {
          pc.lights = li[0];
          Array.prototype.forEach.call(q('ck-lights').children, function (b) {
            b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
          });
          savePhotoClock();
        },
      });
      q('ck-lights').appendChild(chip);
    });

    [['swipe', 'Slide'], ['fade', 'Fade']].forEach(function (tr) {
      var chip = el('button', {
        type: 'button', class: 'chip', role: 'radio', text: tr[1],
        'aria-checked': tr[0] === (pc.transition || 'swipe') ? 'true' : 'false',
        onclick: function () {
          pc.transition = tr[0];
          Array.prototype.forEach.call(q('ck-trans').children, function (b) {
            b.setAttribute('aria-checked', b === chip ? 'true' : 'false');
          });
          savePhotoClock();
        },
      });
      q('ck-trans').appendChild(chip);
    });

    var driftEl = q('ck-drift');
    driftEl.checked = !!pc.drift;
    driftEl.addEventListener('change', function () {
      pc.drift = driftEl.checked;
      savePhotoClock();
    });

    var whisperEl = q('ck-whisper');
    whisperEl.checked = !!pc.whisper;
    whisperEl.addEventListener('change', function () {
      pc.whisper = whisperEl.checked;
      savePhotoClock();
    });

    var weatherEl = q('ck-weather');
    weatherEl.checked = !!pc.weather;
    weatherEl.addEventListener('change', function () {
      pc.weather = weatherEl.checked;
      savePhotoClock();
    });

    var grain = q('ck-grain');
    function showGrain() {
      q('ck-grain-out').textContent = Math.round((pc.grain || 0) * 100) + '%';
    }
    grain.value = String(pc.grain || 0);
    grain.addEventListener('input', function () {
      pc.grain = Number(grain.value);
      showGrain();
      savePhotoClock();
    });
    showGrain();

    // Plain: the lone clock on black. Photos: the Photo Clock, full screen.
    var photo = !!S.display.night_clock_photo;
    function showStyle() {
      q('ck-plain').hidden = photo;
      q('ck-tint-box').hidden = !photo;
      q('ck-photo-note').hidden = !photo;
      var h = q('ck-h');
      if (h) h.textContent = photo ? 'Photo Clock' : 'Minimal Clock';
      var lede = q('ck-lede');
      if (lede) {
        lede.textContent = photo
          ? 'Full-screen photos with live clock. Changes preview live on your display.'
          : 'Minimal clock on black. Changes preview live on your display.';
      }
      firstChip.textContent = photo ? 'Standard' : 'Serif';
      firstChip.style.fontFamily = photo ? CLOCK_PHOTO : CLOCK_SERIF;
      preview();
      Array.prototype.forEach.call(q('ck-style').children, function (b, i) {
        b.setAttribute('aria-checked', (i === 1) === photo ? 'true' : 'false');
      });
    }
    ['Plain', 'Photos'].forEach(function (label, i) {
      q('ck-style').appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: label,
        onclick: function () {
          if ((i === 1) === photo) return;
          photo = i === 1;
          showStyle();
          saveDisplay({ night_clock_photo: photo }, 'change the clock');
        },
      }));
    });
    showStyle();
    showTint();
    q('ck-done').addEventListener('click', sheet.close);
    q('ck-off').addEventListener('click', function () {
      sheet.close();
      saveDisplay({ night_clock_hold: false }, 'change the clock')
        .then(function () { if (!S.display.night_clock_hold) toast('Returned to cards'); });
    });
  }

  // ── The live miniature ────────────────────────────────────────────
  // A snapshot of what the kiosk really shows (/api/control/snapshot),
  // refreshed while this page is in view. Not the dashboard itself in an
  // iframe: drawing the whole 2048x1280 screen at a phone's 3x crashed iOS
  // Safari. Without a snapshot (single-host install, kiosk off) the sketch
  // simply stays.
  var LIVE_MS = 10000;
  function startLive() {
    var w = S.display.viewport_w;
    var h = S.display.viewport_h;
    if (!w || !h) return;
    $('mini').style.aspectRatio = w + ' / ' + h;
    var box = el('div', { class: 'mini-live', 'aria-hidden': 'true' });
    var img = el('img', { alt: '' });
    box.appendChild(img);
    $('mini-frame').insertBefore(box, $('mini-live'));
    var busy = false;
    function grab() {
      if (busy || document.hidden) return;
      busy = true;
      // Load off-screen and swap in whole, so a refresh never flashes.
      var next = new Image();
      next.onload = function () {
        busy = false;
        img.src = next.src;
        box.classList.add('on');
        $('mini-live').hidden = false;
      };
      next.onerror = function () { busy = false; };
      next.src = '/api/control/snapshot?t=' + Date.now();
    }
    grab();
    setInterval(grab, LIVE_MS);
    document.addEventListener('visibilitychange', grab);
  }

  // ── Timers and alarms ─────────────────────────────────────────────
  function refreshTimers() {
    return call('/api/timers').then(function (ts) {
      S.timers = ts;
      var timers = ts.filter(function (t) { return t.kind === 'timer'; }).length;
      $('q-timers').hidden = !timers;
      $('q-timers').textContent = timers;
    }).catch(function () {});
  }
  function checkAlarm() {
    return call('/api/takeover').then(function (t) {
      $('q-dismiss').hidden = !(t && t.card && t.card.kind === 'alarm');
    }).catch(function () {});
  }
  $('q-dismiss').addEventListener('click', function () {
    call('/api/takeover', 'DELETE')
      .then(function () { $('q-dismiss').hidden = true; toast('Alarm off'); })
      .catch(failed('turn off the alarm'));
  });

  // ── Alarms and reminders (kept by Antigua, see pinedaview.alarms) ──
  var DAY_LETTERS = ['M', 'T', 'W', 'T', 'F', 'S', 'S']; // Antigua counts Monday as 0
  var DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
  var alarmPoll = null;

  function loadAlarms() {
    return call('/api/alarms').then(function (rows) {
      S.alarms = rows;
      S.alarmsDown = false;
      var on = rows.filter(function (r) { return r.enabled; }).length;
      var tabBadge = $('tab-alarms-badge');
      if (tabBadge) {
        tabBadge.hidden = !on;
        tabBadge.textContent = on;
      }
    }).catch(function () {
      S.alarmsDown = true;
    });
  }
  function startAlarms() {
    loadAlarms().then(renderAlarms);
    loadCountdowns().then(renderCountdowns);
    clearInterval(alarmPoll);
    // Past ones drop off on their own; so do changes made by voice.
    alarmPoll = setInterval(function () {
      if (!document.hidden) loadAlarms().then(renderAlarms);
    }, 20000);
  }
  function stopAlarms() { clearInterval(alarmPoll); }
  $('alarm-open').addEventListener('click', function () { location.hash = 'alarms'; });

  function pad2(n) { return String(n).padStart(2, '0'); }
  function isoDay(d) {
    return d.getFullYear() + '-' + pad2(d.getMonth() + 1) + '-' + pad2(d.getDate());
  }
  function addDays(d, n) { var c = new Date(d); c.setDate(c.getDate() + n); return c; }
  function clockParts(h, m) {
    return { t: (h % 12 || 12) + ':' + pad2(m), ampm: h < 12 ? 'AM' : 'PM' };
  }
  function repeatText(r) {
    if (!r) return '';
    if (r.indexOf('every:') === 0) {
      var sec = Number(r.slice(6));
      if (sec % 3600 === 0) return sec === 3600 ? 'Every hour' : 'Every ' + sec / 3600 + ' hours';
      return 'Every ' + Math.round(sec / 60) + ' minutes';
    }
    if (r === 'daily') return 'Every day';
    if (r === 'weekdays') return 'Weekdays';
    if (r === 'weekends') return 'Weekends';
    return r.split(',').map(function (i) { return DAY_NAMES[Number(i)]; }).join(', ');
  }
  function dayText(d) {
    var today = new Date();
    if (isoDay(d) === isoDay(today)) return 'Today';
    if (isoDay(d) === isoDay(addDays(today, 1))) return 'Tomorrow';
    return d.toLocaleDateString([], { weekday: 'short', month: 'short', day: 'numeric' });
  }
  function repeatDays(r) {
    if (r === 'daily') return [0, 1, 2, 3, 4, 5, 6];
    if (r === 'weekdays') return [0, 1, 2, 3, 4];
    if (r === 'weekends') return [5, 6];
    return (r || '').split(',').filter(Boolean).map(Number);
  }
  function repeatFrom(days) {
    var key = days.slice().sort().join(',');
    return key === '0,1,2,3,4,5,6' ? 'daily' : key === '0,1,2,3,4' ? 'weekdays'
      : key === '5,6' ? 'weekends' : key;
  }
  function cap(t) { return t ? t.charAt(0).toUpperCase() + t.slice(1) : t; }
  function whatOf(r) {
    return r.kind === 'reminder' ? 'Remind me to ' + (r.message || r.label)
      : r.name ? cap(r.name) : 'Alarm';
  }

  function renderAlarms() {
    var list = $('al-list');
    var empty = $('al-empty');
    list.innerHTML = '';
    if (S.alarmsDown) {
      empty.hidden = false;
      empty.textContent = "Antigua isn't answering, so alarms can't be seen or changed "
        + 'right now. Try again in a minute.';
      return;
    }
    var rows = S.alarms || [];
    empty.hidden = rows.length > 0;
    empty.textContent = 'Nothing set. Add one above, or ask Antigua.';
    rows.forEach(function (r) {
      var at = new Date(r.fires_at * 1000);
      var p = r.hour !== null && r.hour !== undefined
        ? clockParts(r.hour, r.minute) : clockParts(at.getHours(), at.getMinutes());
      var when = repeatText(r.repeat) || (r.enabled ? dayText(at) : 'Once');
      if (!r.speak) when += ' · Screen only';
      var sw = el('input', {
        type: 'checkbox', class: 'switch', role: 'switch',
        'aria-label': whatOf(r) + ' at ' + p.t + ' ' + p.ampm,
      });
      sw.checked = r.enabled;
      sw.addEventListener('change', function () { switchAlarm(r, sw.checked); });
      var t = el('span', { class: 't' }, [
        document.createTextNode(p.t), el('small', { text: p.ampm }),
      ]);
      list.appendChild(el('li', { class: 'al' + (r.enabled ? '' : ' off') }, [
        el('button', {
          type: 'button', class: 'open', 'aria-label': 'Change ' + whatOf(r),
          onclick: function () { openAlarm(r.kind, r); },
        }, [
          t, el('span', { class: 'what', text: whatOf(r) }),
          el('span', { class: 'd', text: when }),
        ]),
        sw,
      ]));
    });
  }

  function switchAlarm(r, on) {
    call('/api/alarms/' + encodeURIComponent(r.id), 'PATCH', { enabled: on })
      .then(function (row) {
        if (on) {
          var at = new Date(row.fires_at * 1000);
          var p = clockParts(at.getHours(), at.getMinutes());
          var day = row.repeat ? '' : ', ' + dayText(at).toLowerCase();
          toast('On for ' + p.t + ' ' + p.ampm + day);
        }
      })
      .catch(function (e) {
        if (e.status === 404) toast("That one's time has passed, so it's gone");
        else failed(on ? 'turn it on' : 'turn it off')();
      })
      .then(loadAlarms).then(renderAlarms);
  }

  // ── Countdowns (the glance line's dates, see pinedaview.glance) ────
  var LEADS = [[3, '3 days before'], [7, 'A week before'], [14, 'Two weeks'], [30, 'A month']];

  function loadCountdowns() {
    return call('/api/countdowns').then(function (rows) { S.countdowns = rows; })
      .catch(function () { S.countdowns = S.countdowns || []; });
  }
  function cdWhen(r) {
    var d = new Date(r.date + 'T12:00:00');
    var opts = r.yearly ? { month: 'long', day: 'numeric' }
      : { month: 'long', day: 'numeric', year: 'numeric' };
    return d.toLocaleDateString([], opts) + (r.yearly ? ' · Every year' : '');
  }
  function renderCountdowns() {
    var list = $('cd-list');
    list.innerHTML = '';
    var rows = S.countdowns || [];
    $('cd-empty').hidden = rows.length > 0;
    rows.forEach(function (r) {
      var big = r.days === null || r.days === undefined ? 'Past' : r.days === 0 ? 'Today'
        : String(r.days);
      var unit = r.days === 1 ? 'day' : r.days > 1 ? 'days' : '';
      var t = el('span', { class: 't' }, [
        document.createTextNode(big), unit ? el('small', { text: unit }) : null,
      ]);
      list.appendChild(el('li', { class: 'al cd' + (r.days === null ? ' off' : '') }, [
        el('button', {
          type: 'button', class: 'open', 'aria-label': 'Change ' + r.name,
          onclick: function () { openCountdown(r); },
        }, [t, el('span', { class: 'what', text: r.name }),
          el('span', { class: 'd', text: cdWhen(r) })]),
      ]));
    });
  }
  $('cd-add').addEventListener('click', function () { openCountdown(null); });

  function openCountdown(row) {
    var sheet = openSheet('countdown-tpl');
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var lead = row ? row.lead_days : 7;
    q('cd-sheet-h').textContent = row ? 'Change countdown' : 'New countdown';
    q('cd-save').textContent = row ? 'Save' : 'Add countdown';
    q('cd-delete').hidden = !row;
    q('cd-name').value = row ? row.name : '';
    q('cd-date').value = row ? row.date : '';
    q('cd-yearly').checked = row ? row.yearly : false;
    function drawLead() {
      sheet.root.querySelectorAll('#cd-lead .chip').forEach(function (c) {
        c.setAttribute('aria-checked', Number(c.dataset.lead) === lead ? 'true' : 'false');
      });
    }
    LEADS.forEach(function (l) {
      q('cd-lead').appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: l[1], 'data-lead': String(l[0]),
        onclick: function () { lead = l[0]; drawLead(); },
      }));
    });
    if (LEADS.every(function (l) { return l[0] !== lead; })) {
      q('cd-lead').appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', 'data-lead': String(lead),
        text: lead + ' days before', onclick: function () { drawLead(); },
      }));
    }
    drawLead();
    q('cd-cancel').addEventListener('click', sheet.close);
    q('cd-delete').addEventListener('click', function () {
      call('/api/countdowns/' + encodeURIComponent(row.id), 'DELETE')
        .catch(function (e) { if (e.status !== 404) throw e; })
        .then(function () { sheet.close(); toast('Deleted'); })
        .catch(failed('delete it'))
        .then(loadCountdowns).then(renderCountdowns);
    });
    q('cd-save').addEventListener('click', function () {
      var body = {
        name: q('cd-name').value.trim(), date: q('cd-date').value,
        yearly: q('cd-yearly').checked, lead_days: lead,
      };
      if (!body.name) { q('cd-name').focus(); return; }
      if (!body.date) { q('cd-date').focus(); return; }
      var btn = q('cd-save');
      btn.disabled = true;
      var req = row ? call('/api/countdowns/' + encodeURIComponent(row.id), 'PATCH', body)
        : call('/api/countdowns', 'POST', body);
      req.then(function (made) {
        sheet.close();
        if (made.days === null) toast("That date's gone by. Turn on Every year to keep it.");
        else toast(made.days === 0 ? body.name + ' is today' : body.name + ' in '
          + made.days + (made.days === 1 ? ' day' : ' days'));
      })
        .catch(function () { btn.disabled = false; failed('save it')(); })
        .then(loadCountdowns).then(renderCountdowns);
    });
  }

  // ── Music videos (pinedaview.music_videos) ────────────────────────
  var MV = null;
  var mvPoll = null;
  var HOT_STEPS = [5, 10, 20, 40, 60, 100, 150, 200, 300, 500, 0];
  var COLD_STEPS = [10, 25, 50, 100, 150, 200, 300, 400, 500, 750, 0];
  var MODE_HINT = {
    album_art: 'A big album cover over the artist\u2019s clips, softly blurred.',
    video: 'The clips sharp and full screen, music card in the corner.',
    off: 'The Photo Clock as usual while music plays.',
  };
  function gb(bytes) {
    var g = bytes / 1073741824;
    return g >= 10 ? Math.round(g) + ' GB' : g >= 1 ? g.toFixed(1) + ' GB'
      : Math.max(1, Math.round(bytes / 1048576)) + ' MB';
  }
  function stepOf(steps, v) {
    var i = steps.indexOf(v);
    if (i >= 0) return i;
    for (var k = 0; k < steps.length - 1; k++) if (steps[k] >= v) return k;
    return steps.length - 1;
  }
  function limitText(v) { return v ? v + ' GB' : 'No limit'; }
  function bar(id, used, limitGb, pinned) {
    var b = $(id);
    b.hidden = !limitGb;
    if (!limitGb) return;
    var cap = limitGb * 1073741824;
    var pct = function (n) { return Math.min(100, (n / cap) * 100).toFixed(1) + '%'; };
    b.querySelector('.used').style.width = pct(used);
    var pin = b.querySelector('.pin');
    if (pin) pin.style.width = pct(pinned);
  }
  function ago(t) {
    if (!t) return 'not played yet';
    var h = (Date.now() / 1000 - t) / 3600;
    return h < 1 ? 'played just now' : h < 24 ? 'played ' + Math.round(h) + ' h ago'
      : 'played ' + Math.round(h / 24) + (Math.round(h / 24) === 1 ? ' day ago' : ' days ago');
  }
  function drawTop() {
    var top = MV.artists.filter(function (a) { return a.score >= 0.05; })
      .sort(function (a, b) { return b.score - a.score; }).slice(0, 10);
    var ol = $('mv-top');
    ol.innerHTML = '';
    var max = top.length ? top[0].score : 1;
    top.forEach(function (a) {
      var heat = el('span', { class: 'heat', 'aria-hidden': 'true' });
      heat.style.width = Math.max(4, (a.score / max) * 100).toFixed(0) + '%';
      ol.appendChild(el('li', {}, [
        el('span', { class: 'who', text: a.artist }),
        el('span', { class: 'tag', text: a.pinned ? 'Pinned' : a.tier === 'cold' ? 'Archived' : 'Ready' }),
        heat,
        el('span', { class: 'd', text: a.plays + (a.plays === 1 ? ' play · ' : ' plays · ') + ago(a.last_played) }),
      ]));
    });
    $('mv-top-s').textContent = top.length
      ? 'What plays often stays ready; each play counts half as much after two weeks.'
      : 'Nothing yet. It learns from what plays: each play counts half as much after two weeks.';
    var next = MV.up_next && MV.artists.find(function (a) { return a.slug === MV.up_next; });
    $('mv-next').hidden = !MV.up_next;
    $('mv-next').textContent = MV.up_next ? 'Up next: ' + (next ? next.artist : MV.up_next)
      + (next ? (next.tier === 'cold' ? ', coming back from the archive.' : ', ready.') : ', fetching.') : '';
  }
  var mvOpen = null;
  function mvAct(path, method, body, done) {
    return call(path, method, body).then(function () { toast(done); })
      .catch(function (e) {
        var why = e && e.status === 409 ? 'It’s playing or being fetched right now.'
          : e && e.status === 503 ? 'The archive isn’t reachable.' : null;
        if (why) toast(why); else failed('do that')();
      }).then(loadMV);
  }
  function mvActions(a) {
    var base = '/api/music-videos/' + encodeURIComponent(a.slug);
    var btn = function (text, cls, fn, label) {
      return el('button', { type: 'button', class: cls || null, text: text,
        'aria-label': label ? label + ' ' + a.artist : null, onclick: fn });
    };
    var pin = btn(a.pinned ? 'Pinned' : 'Pin', a.pinned ? 'on' : null, function () {
      mvAct(base, 'PATCH', { pinned: !a.pinned }, a.pinned ? 'Unpinned ' + a.artist
        : 'Pinned: ' + a.artist + ' stays ready' + (a.tier === 'cold' ? ', coming back now.' : '.'));
    }, a.pinned ? 'Unpin' : 'Pin');
    pin.setAttribute('aria-pressed', a.pinned ? 'true' : 'false');
    var tier = a.tier === 'cold'
      ? btn('Bring back', null, function () { mvAct(base + '/restore', 'POST', undefined, 'Bringing ' + a.artist + ' back…'); }, 'Bring back')
      : btn('Archive', null, function () { mvAct(base + '/archive', 'POST', undefined, 'Archived ' + a.artist); }, 'Archive');
    if (a.tier === 'hot' && !MV.cold_available) tier.disabled = true;
    return el('div', { class: 'mv-acts' }, [
      pin, tier,
      btn('Fetch again', null, function () { mvAct(base + '/refetch', 'POST', undefined, 'Fetching ' + a.artist + ' again'); }, 'Fetch again'),
      btn('Delete', 'danger', function () {
        mvAct(base, 'DELETE', undefined, 'Deleted. Fetched again next time they play.');
      }, 'Delete clips of'),
    ]);
  }
  function drawMV() {
    if (!MV) return;
    $('mv-find').addEventListener('input', drawMV);
    drawMVSettings(MV.prefs);
    drawMVStatus();
    drawTop();
    drawMVList();
  }
  // The mode chips and the two space limits with their bars.
  function drawMVSettings(p) {
    document.querySelectorAll('#mv-mode .chip').forEach(function (c) {
      c.setAttribute('aria-checked', c.dataset.mode === p.mode ? 'true' : 'false');
    });
    $('mv-mode-s').textContent = MV.configured ? MODE_HINT[p.mode]
      : 'Not set up on the server yet ([music_videos] hot_dir).';
    $('mv-space').hidden = !MV.configured;
    $('mv-hot').value = stepOf(HOT_STEPS, p.hot_limit_gb);
    $('mv-cold').value = stepOf(COLD_STEPS, p.cold_limit_gb);
    $('mv-hot-v').textContent = limitText(p.hot_limit_gb);
    $('mv-cold-v').textContent = limitText(p.cold_limit_gb);
    $('mv-hot-s').textContent = 'Using ' + gb(MV.hot_bytes) + ' · ' + MV.hot_artists
      + (MV.hot_artists === 1 ? ' artist' : ' artists')
      + (MV.pinned_bytes ? ' (' + gb(MV.pinned_bytes) + ' pinned)' : '')
      + '. Past the limit, the least played move to the archive.'
      + (MV.fetching ? ' Fetching ' + MV.fetching + '…' : '');
    bar('mv-hot-bar', MV.hot_bytes, p.hot_limit_gb, MV.pinned_bytes);
    bar('mv-cold-bar', MV.cold_available ? MV.cold_bytes : 0, p.cold_limit_gb, 0);
    $('mv-cold-s').textContent = MV.cold_available
      ? 'Using ' + gb(MV.cold_bytes) + ' · ' + MV.cold_artists + ' artists. Past the limit, the least played are deleted.'
      : 'The archive isn\u2019t reachable, so the least played are deleted instead.';
  }
  // What is being fetched or queued, and the last fetch that failed.
  function drawMVStatus() {
    var queue = MV.queue || [];
    var q = $('mv-queue');
    q.hidden = !MV.fetching && !queue.length;
    q.textContent = (MV.fetching ? 'Fetching ' + MV.fetching + ' now. ' : '')
      + (queue.length ? 'Next: ' + queue.slice(0, 5).join(', ')
        + (queue.length > 5 ? ' and ' + (queue.length - 5) + ' more' : '') + '.' : '');
    var err = MV.last_error;
    var e = $('mv-error');
    e.hidden = !err;
    if (err) {
      var mins = Math.max(1, Math.round((Date.now() / 1000 - err.at) / 60));
      var when = mins < 60 ? mins + ' min ago' : Math.round(mins / 60) + ' h ago';
      e.textContent = err.permanent
        ? 'No usable videos for ' + err.artist + ' (' + when + '). Tried again in 30 days, or now with Fetch these.'
        : 'Couldn’t fetch ' + err.artist + ' ' + when + ': ' + err.error
          + '. Usually YouTube or an out-of-date yt-dlp; it tries again in a couple of hours.';
    }
    clearTimeout(mvPoll);
    if (MV.fetching || queue.length) {
      mvPoll = setTimeout(function () { if (!document.hidden) loadMV(); }, 8000);
    }
  }
  // The artists, filtered by the search box, the first 60 shown.
  function drawMVList() {
    var list = $('mv-list');
    list.innerHTML = '';
    $('mv-empty').hidden = MV.artists.length > 0;
    $('mv-more-n').textContent = MV.artists.length ? '(' + MV.artists.length + ')' : '';
    var find = $('mv-find').value.trim().toLowerCase();
    var found = MV.artists.filter(function (a) {
      return !find || a.artist.toLowerCase().indexOf(find) >= 0;
    });
    var shown = $('mv-more-shown');
    shown.hidden = found.length <= 60 && !(find && !found.length);
    shown.textContent = find && !found.length ? 'No artist matches “' + $('mv-find').value.trim() + '”.'
      : 'Showing 60 of ' + found.length + '. Search to find the rest.';
    found.slice(0, 60).forEach(function (a) { list.appendChild(mvRow(a)); });
  }
  function mvRow(a) {
    var sw = el('input', { type: 'checkbox', class: 'switch', role: 'switch',
      'aria-label': 'Show ' + a.artist });
    sw.checked = !a.hidden;
    sw.addEventListener('change', function () {
      call('/api/music-videos/' + encodeURIComponent(a.slug), 'PATCH', { hidden: !sw.checked })
        .then(function () { toast(sw.checked ? 'Showing ' + a.artist : 'Hidden: ' + a.artist); })
        .catch(failed('change that')).then(loadMV);
    });
    var open = mvOpen === a.slug;
    return el('li', { class: 'al' + (a.hidden ? ' off' : '') }, [
      a.tier === 'hot' ? el('img', { src: '/api/music-videos/' + a.slug + '/poster.jpg', alt: '', loading: 'lazy' })
        : el('img', { alt: '' }),
      el('button', { type: 'button', class: 'open', 'aria-expanded': open ? 'true' : 'false',
        onclick: function () { mvOpen = open ? null : a.slug; drawMV(); } }, [
        el('span', { class: 'what', text: a.artist }),
        el('span', { class: 'd', text: a.clips.length + ' clips · ' + gb(a.bytes)
          + (a.pinned ? ' · Pinned' : a.tier === 'cold' ? ' · Archived' : '') }),
      ]),
      sw,
      open ? mvActions(a) : null,
    ]);
  }
  function loadMV() {
    return call('/api/music-videos').then(function (r) { MV = r; drawMV(); })
      .catch(function () { $('mv-sec').hidden = true; syncJump(); });
  }
  function saveMV(change) {
    var prefs = Object.assign({}, MV.prefs, change);
    MV.prefs = prefs;
    drawMV();
    call('/api/music-videos/prefs', 'PUT', prefs).catch(failed('save that')).then(loadMV);
  }
  document.querySelectorAll('#mv-mode .chip').forEach(function (c) {
    c.addEventListener('click', function () { saveMV({ mode: c.dataset.mode }); });
  });
  $('mv-hot').addEventListener('input', function () {
    $('mv-hot-v').textContent = limitText(HOT_STEPS[Number(this.value)]);
  });
  $('mv-hot').addEventListener('change', function () { saveMV({ hot_limit_gb: HOT_STEPS[Number(this.value)] }); });
  $('mv-cold').addEventListener('input', function () {
    $('mv-cold-v').textContent = limitText(COLD_STEPS[Number(this.value)]);
  });
  $('mv-cold').addEventListener('change', function () { saveMV({ cold_limit_gb: COLD_STEPS[Number(this.value)] }); });
  $('mv-ahead-go').addEventListener('click', function () {
    // One per line; a single line of names can be split by commas instead.
    var text = $('mv-ahead-in').value.trim();
    var lines = text.split(text.indexOf('\n') >= 0 ? /\n+/ : /,+/)
      .map(function (l) { return l.trim(); }).filter(Boolean);
    if (!lines.length) { $('mv-ahead-in').focus(); return; }
    var btn = this;
    btn.disabled = true;
    call('/api/music-videos/prefetch', 'POST', { artists: lines.slice(0, 60) })
      .then(function (r) {
        $('mv-ahead-in').value = '';
        var bits = [];
        if (r.queued.length) bits.push(r.queued.length + ' lined up');
        if (r.cached.length) bits.push(r.cached.length + ' already here');
        if (r.waiting.length) bits.push(r.waiting.length + ' already on the way');
        toast(bits.join(', ') || 'Nothing to fetch');
      })
      .catch(failed('line them up'))
      .then(function () { btn.disabled = false; return loadMV(); });
  });
  loadMV();

  // ── Glance line settings ───────────────────────────────────────────
  var GL = null;
  var DOOR_AFTER = [10, 20, 30, 60];
  function drawGlance() {
    if (!GL) return;
    document.querySelectorAll('#glance-sec [data-gl]').forEach(function (sw) {
      sw.checked = !!GL[sw.dataset.gl];
    });
    $('gl-rules').hidden = !GL.enabled;
    $('gl-bed-at').value = GL.bedtime_start;
    var box = $('gl-door-after');
    box.innerHTML = '';
    DOOR_AFTER.forEach(function (m) {
      box.appendChild(el('button', {
        type: 'button', class: 'chip', role: 'radio', text: 'After ' + m + ' min',
        'aria-checked': GL.door_after_m === m ? 'true' : 'false', disabled: !GL.doors,
        onclick: function () { saveGlance({ door_after_m: m }); },
      }));
    });
  }
  function saveGlance(change) {
    var before = GL;
    GL = Object.assign({}, GL, change);
    drawGlance();
    call('/api/glance', 'PUT', GL).then(function (saved) { GL = saved; drawGlance(); })
      .catch(function () { GL = before; drawGlance(); failed('save that')(); });
  }
  document.querySelectorAll('#glance-sec [data-gl]').forEach(function (sw) {
    sw.addEventListener('change', function () {
      var change = {};
      change[sw.dataset.gl] = sw.checked;
      saveGlance(change);
    });
  });
  $('gl-bed-at').addEventListener('change', function () {
    if (/^[0-9]{2}:[0-9]{2}$/.test(this.value)) saveGlance({ bedtime_start: this.value });
  });
  call('/api/glance').then(function (prefs) { GL = prefs; drawGlance(); })
    .catch(function () { $('glance-sec').hidden = true; });

  // ── Recipes (Antigua's recipe box, see pinedaview.recipes) ─────────
  var RC = { box: null, down: false, view: 'favorites', open: {} };
  var HEART = '<path d="M12 20s-7-4.4-7-10a4 4 0 0 1 7-2.6A4 4 0 0 1 19 10c0 5.6-7 10-7 10z"/>';
  var PLATE = '<circle cx="12" cy="12" r="6.5"/><circle cx="12" cy="12" r="3.5"/>'
    + '<path d="M3 5v4a1.5 1.5 0 0 0 1.5 1.5V19M4.5 5v3M6 5v4a1.5 1.5 0 0 1-1.5 1.5"/>'
    + '<path d="M21 19V5c-1.5.8-2.3 3-2.3 6H21"/>';

  function startRecipes() {
    call('/api/recipes').then(function (box) {
      RC.box = box;
      RC.down = false;
    }).catch(function () { RC.down = true; }).then(renderRecipes);
  }

  function svg(paths, cls) {
    return el('span', { class: cls || '', html: '<svg viewBox="0 0 24 24" fill="none" '
      + 'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
      + 'stroke-linejoin="round" aria-hidden="true">' + paths + '</svg>' });
  }

  function recipeMinutes(m) {
    if (!m) return '';
    if (m < 60) return m + ' min';
    var h = Math.floor(m / 60);
    return m % 60 ? h + ' hr ' + (m % 60) + ' min' : h + ' hr';
  }

  function recipeWhen(ts) {
    var at = new Date(ts * 1000);
    var today = new Date();
    var days = Math.round((new Date(today.toDateString()) - new Date(at.toDateString())) / 864e5);
    var p = clockParts(at.getHours(), at.getMinutes());
    var time = p.t + ' ' + p.ampm;
    if (days === 0) return 'Today, ' + time;
    if (days === 1) return 'Yesterday, ' + time;
    var opts = { month: 'short', day: 'numeric' };
    if (at.getFullYear() !== today.getFullYear()) opts.year = 'numeric';
    return at.toLocaleDateString(undefined, opts);
  }

  function renderRecipes() {
    var list = $('rc-list');
    var empty = $('rc-empty');
    var fav = RC.view === 'favorites';
    $('rc-tab-fav').setAttribute('aria-pressed', fav ? 'true' : 'false');
    $('rc-tab-hist').setAttribute('aria-pressed', fav ? 'false' : 'true');
    list.innerHTML = '';
    if (RC.down) {
      empty.hidden = false;
      empty.textContent = "Antigua isn't answering, so recipes can't be seen right now. "
        + 'Try again in a minute.';
      return;
    }
    if (!RC.box) return;
    var rows = fav ? RC.box.favorites : RC.box.history;
    empty.hidden = rows.length > 0;
    empty.textContent = fav
      ? 'No favorites yet. While a recipe’s open, say “Alexa, favorite this recipe”.'
      : 'Nothing cooked yet. Ask Antigua for a recipe and it shows up here.';
    rows.forEach(function (r, i) {
      var key = RC.view + i;
      var bits = [];
      if (fav) {
        bits = [r.source, recipeMinutes(r.total_min)].filter(Boolean);
      } else {
        bits = [recipeWhen(r.at), r.source].filter(Boolean);
      }
      var d = el('span', { class: 'rc-d', text: bits.join(' · ') });
      if (!fav && r.cooked) {
        d.appendChild(document.createTextNode(' · '));
        d.appendChild(el('span', { class: 'ok', text: 'Cooked' }));
      }
      var pic = r.image
        ? el('img', { class: 'rc-pic', src: r.image, alt: '', loading: 'lazy',
            referrerpolicy: 'no-referrer' })
        : svg(PLATE, 'rc-pic none');
      if (r.image) {
        pic.addEventListener('error', function () { pic.replaceWith(svg(PLATE, 'rc-pic none')); });
      }
      var heart = el('button', {
        type: 'button', class: 'rc-heart', 'aria-pressed': r.favorite ? 'true' : 'false',
        'aria-label': (r.favorite ? 'Unfavorite ' : 'Favorite ') + r.title,
        html: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" '
          + 'stroke-linejoin="round" aria-hidden="true">' + HEART + '</svg>',
        onclick: function () { favoriteRecipe(r, !r.favorite); },
      });
      var opened = !!RC.open[key];
      var head = el('div', { class: 'rc-head' }, [
        el('button', {
          type: 'button', class: 'rc-open', 'aria-expanded': opened ? 'true' : 'false',
          onclick: function () { RC.open[key] = !RC.open[key]; renderRecipes(); },
        }, [pic, el('span', { class: 'rc-words' }, [
          el('span', { class: 'rc-title', text: r.title }), d,
        ])]),
        heart,
      ]);
      var li = el('li', { class: 'rc' }, [head]);
      if (opened) li.appendChild(recipeBody(r));
      list.appendChild(li);
    });
  }

  function recipeBody(r) {
    var stats = [];
    if (r.rating) {
      stats.push('★ ' + r.rating.toFixed(1)
        + (r.rating_count ? ' (' + r.rating_count.toLocaleString() + ')' : ''));
    }
    if (r.total_min) stats.push(recipeMinutes(r.total_min));
    if (r.servings) stats.push(r.servings.charAt(0).toUpperCase() + r.servings.slice(1));
    var actions = [el('button', {
      type: 'button', class: 'q', text: 'Show on the display',
      onclick: function () { showRecipe(r); },
    })];
    if (r.url) {
      actions.push(el('a', {
        class: 'q', href: r.url, target: '_blank', rel: 'noopener noreferrer',
        text: 'Open the full recipe ↗',
      }));
    }
    var body = el('div', { class: 'rc-body' }, [
      stats.length ? el('div', { class: 'rc-stats' },
        stats.map(function (t) { return el('span', { text: t }); })) : null,
      el('div', { class: 'rc-actions' }, actions),
      el('h3', { text: 'Ingredients' }),
      el('ul', {}, r.ingredients.map(function (t) { return el('li', { text: t }); })),
      el('h3', { text: 'Steps' }),
      el('ol', {}, r.steps.map(function (t) { return el('li', { text: t }); })),
    ]);
    if (r.url) {
      var host = r.url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0];
      body.appendChild(el('p', { class: 'rc-src' }, [
        document.createTextNode('From ' + (r.source || host) + ': '),
        el('a', { href: r.url, target: '_blank', rel: 'noopener noreferrer', text: host }),
      ]));
    }
    return body;
  }

  function favoriteRecipe(r, on) {
    call('/api/recipes/' + encodeURIComponent(r.id) + '/favorite', on ? 'POST' : 'DELETE')
      .then(function () {
        toast(on ? 'Saved to favorites' : 'Taken out of favorites');
        startRecipes();
      })
      .catch(failed(on ? 'save it' : 'take it out'));
  }

  function showRecipe(r) {
    call('/api/recipes/' + encodeURIComponent(r.id) + '/show', 'POST')
      .then(function (res) {
        toast(res && res.shown ? 'On the display. Say “Alexa, I’m ready”.'
          : "Opened, but there's no display to show it on");
        startRecipes();
      })
      .catch(failed('put it on the display'));
  }

  $('rc-tab-fav').addEventListener('click', function () { RC.view = 'favorites'; renderRecipes(); });
  $('rc-tab-hist').addEventListener('click', function () { RC.view = 'history'; renderRecipes(); });

  $('al-add-alarm').addEventListener('click', function () { openAlarm('alarm'); });
  $('al-add-reminder').addEventListener('click', function () { openAlarm('reminder'); });

  // The form, for a new alarm or reminder or for changing one (`row`).
  function openAlarm(kind, row) {
    var sheet = openSheet('alarm-tpl');
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var reminder = kind === 'reminder';
    // What the When chips and the day buttons say.
    var form = { when: 'today', days: [] };
    var now = new Date();

    q('al-h').textContent = (row ? 'Change ' : 'New ') + (reminder ? 'reminder' : 'alarm');
    q('al-save').textContent = row ? 'Save' : reminder ? 'Set reminder' : 'Set alarm';
    q('al-msg-box').hidden = !reminder;
    q('al-name-box').hidden = reminder;
    q('al-delete').hidden = !row;
    q('al-date').min = isoDay(now);

    DAY_LETTERS.forEach(function (letter, i) {
      q('al-days').appendChild(el('button', {
        type: 'button', class: 'day', 'aria-pressed': 'false', 'aria-label': DAY_NAMES[i],
        'data-i': String(i), text: letter,
        onclick: function () {
          var at = form.days.indexOf(i);
          if (at < 0) form.days.push(i); else form.days.splice(at, 1);
          drawWhen();
        },
      }));
    });
    fillAlarmForm(q, form, row, reminder, now);

    function drawWhen() { drawAlarmWhen(sheet.root, q, form, reminder); }
    sheet.root.querySelectorAll('#al-when .chip').forEach(function (c) {
      c.addEventListener('click', function () {
        form.when = c.dataset.when;
        if (form.when === 'repeat' && !form.days.length) form.days = [0, 1, 2, 3, 4, 5, 6];
        if (form.when === 'day' && !q('al-date').value) {
          q('al-date').value = isoDay(addDays(new Date(), 2));
        }
        drawWhen();
        if (form.when === 'day') q('al-date').focus();
      });
    });
    ['al-time', 'al-name', 'al-msg', 'al-speak'].forEach(function (id) {
      q(id).addEventListener('input', drawWhen);
      q(id).addEventListener('change', drawWhen);
    });
    drawWhen();

    q('al-cancel').addEventListener('click', sheet.close);
    q('al-delete').addEventListener('click', function () { deleteAlarm(sheet, row); });
    q('al-save').addEventListener('click', function () {
      var body = alarmBody(q, kind, form);
      if (body) saveAlarm(q('al-save'), sheet, body, row, reminder);
    });
    if (!row) (reminder ? q('al-msg') : q('al-time')).focus();
    else q('al-save').focus({ preventScroll: true });
  }

  // The form as `row` has it, or a new one: an alarm at 7, a reminder an
  // hour from now on the hour.
  function fillAlarmForm(q, form, row, reminder, now) {
    if (!row) {
      var start = reminder ? new Date(now.getTime() + 3600e3) : null;
      q('al-time').value = reminder ? pad2(start.getHours()) + ':00' : '07:00';
      if (reminder && start.getDate() !== now.getDate()) form.when = 'tomorrow';
      return;
    }
    var at = new Date(row.fires_at * 1000);
    var set = row.hour !== null && row.hour !== undefined;   // else the time it fires
    q('al-time').value = pad2(set ? row.hour : at.getHours()) + ':'
      + pad2(set ? row.minute : at.getMinutes());
    q('al-msg').value = row.message || '';
    q('al-name').value = row.name || '';
    q('al-speak').checked = row.speak;
    if (row.repeat && row.repeat.indexOf('every:') !== 0) {
      form.when = 'repeat';
      form.days = repeatDays(row.repeat);
    } else if (isoDay(at) === isoDay(addDays(now, 1))) {
      form.when = 'tomorrow';
    } else if (isoDay(at) !== isoDay(now)) {
      form.when = 'day';
      q('al-date').value = isoDay(at);
    }
  }

  // The When chips, date, day buttons and the spoken-line hint, as the form
  // stands; a time already gone today moves "Today" to tomorrow.
  function drawAlarmWhen(root, q, form, reminder) {
    var gone = timePassedToday(q('al-time').value);
    if (gone && form.when === 'today') form.when = 'tomorrow';
    root.querySelectorAll('#al-when .chip').forEach(function (c) {
      c.setAttribute('aria-checked', c.dataset.when === form.when ? 'true' : 'false');
      c.disabled = c.dataset.when === 'today' && gone;
    });
    q('al-date').hidden = form.when !== 'day';
    q('al-days').hidden = form.when !== 'repeat';
    root.querySelectorAll('.day').forEach(function (b) {
      b.setAttribute('aria-pressed', form.days.indexOf(Number(b.dataset.i)) >= 0 ? 'true' : 'false');
    });
    var named = (q('al-name').value || '').trim();
    var msg = (q('al-msg').value || '').trim().replace(/^remind me to\s+/i, '');
    q('al-speak-s').textContent = !q('al-speak').checked
      ? 'Only the screen shows it. Antigua stays quiet.'
      : reminder ? 'Antigua says "Reminder: ' + (msg || 'call mom') + '."'
      : 'Antigua says "Your ' + (named ? named.toLowerCase() + ' ' : '')
        + 'alarm is going off" and keeps ringing until you say stop.';
  }

  function timePassedToday(value) {
    var hm = (value || '').split(':');
    if (hm.length < 2) return false;
    var t = new Date();
    t.setHours(Number(hm[0]), Number(hm[1]), 0, 0);
    return t <= new Date();
  }

  // What to send for the form, or null after pointing at what's missing.
  function alarmBody(q, kind, form) {
    var reminder = kind === 'reminder';
    var body = { kind: kind, time: q('al-time').value, speak: q('al-speak').checked };
    if (!/^\d{1,2}:\d{2}$/.test(body.time)) { q('al-time').focus(); return null; }
    if (reminder) {
      body.message = q('al-msg').value.trim().replace(/^remind me to\s+/i, '');
      if (!body.message) { q('al-msg').focus(); return null; }
    } else if (q('al-name').value.trim()) {
      body.name = q('al-name').value.trim();
    }
    if (form.when === 'today') body.date = isoDay(new Date());
    else if (form.when === 'tomorrow') body.date = isoDay(addDays(new Date(), 1));
    else if (form.when === 'day') {
      if (!q('al-date').value) { q('al-date').focus(); return null; }
      body.date = q('al-date').value;
    } else {
      if (!form.days.length) { toast('Pick at least one day'); return null; }
      body.repeat = repeatFrom(form.days);
    }
    return body;
  }

  function saveAlarm(btn, sheet, body, row, reminder) {
    btn.disabled = true;
    // A change is a new one, then the old one deleted, so a failure
    // never leaves you with neither.
    call('/api/alarms', 'POST', body)
      .then(function (made) {
        var gone = row ? call('/api/alarms/' + encodeURIComponent(row.id), 'DELETE')
          .catch(function () {}) : null;
        return Promise.resolve(gone).then(function () { return made; });
      })
      .then(function (made) {
        sheet.close();
        var at = new Date(made.fires_at * 1000);
        var p = clockParts(at.getHours(), at.getMinutes());
        var day = made.repeat ? repeatText(made.repeat).toLowerCase() : dayText(at).toLowerCase();
        toast((reminder ? 'Reminder' : 'Alarm') + (row ? ' changed: ' : ' set: ')
          + p.t + ' ' + p.ampm + ', ' + day);
      })
      .catch(function (e) {
        btn.disabled = false;
        if (e.status === 400 && e.detail) toast(cap(e.detail));
        else if (e.status === 503) toast("Antigua isn't answering. Try again in a minute.");
        else failed(row ? 'save it' : 'set it')();
      })
      .then(loadAlarms).then(renderAlarms);
  }

  function deleteAlarm(sheet, row) {
    call('/api/alarms/' + encodeURIComponent(row.id), 'DELETE')
      .catch(function (e) { if (e.status !== 404) throw e; })
      .then(function () { sheet.close(); toast('Deleted'); })
      .catch(failed('delete it'))
      .then(loadAlarms).then(renderAlarms);
  }

  // ── Device health ─────────────────────────────────────────────────
  var healthTimer = null;
  function day(iso) {
    if (!iso) return '';
    var d = new Date(iso + 'T12:00:00');
    var today = new Date(); today.setHours(12, 0, 0, 0);
    var n = Math.round((today - d) / 86400000);
    return n <= 0 ? 'today' : n === 1 ? 'yesterday'
      : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }
  function drawBrowsers() {
    call('/api/browsers').then(function (list) {
      var box = $('browsers');
      box.textContent = '';
      $('browsers-sec').hidden = false;
      list.forEach(function (b) {
        var sub = b['this']
          ? 'You’re using this one. Connected ' + day(b.paired_at) + '.'
          : b.paired_at === b.last_seen ? 'Connected ' + day(b.paired_at) + '.'
          : 'Connected ' + day(b.paired_at) + ', last used ' + day(b.last_seen) + '.';
        var rm = el('button', { type: 'button', class: 'rm', text: 'Remove',
          'aria-label': 'Remove ' + b.name });
        var sure = null;
        rm.addEventListener('click', function () {
          if (!rm.classList.contains('sure')) {
            rm.classList.add('sure');
            rm.textContent = 'Confirm';
            sure = setTimeout(function () {
              rm.classList.remove('sure');
              rm.textContent = 'Remove';
            }, 4000);
            return;
          }
          clearTimeout(sure);
          call('/api/browsers/' + b.id, 'DELETE').then(function () {
            if (b['this']) { location.replace('/pair'); return; }
            toast(b.name + ' removed');
            drawBrowsers();
          }).catch(function () { toast("Couldn't remove it. Try again."); });
        });
        box.appendChild(el('div', { class: 'restart browser' }, [
          el('span', {}, [el('span', { class: 't', text: b.name }), el('span', { class: 's', text: sub })]),
          rm,
        ]));
      });
    }).catch(function () { $('browsers-sec').hidden = true; });
  }
  function startHealth() {
    drawBrowsers();
    refreshHealth();
    if (!healthTimer) healthTimer = setInterval(refreshHealth, 5000);
  }
  function stopHealth() {
    clearInterval(healthTimer);
    healthTimer = null;
  }
  function busyWord(st) {
    var r = st.load1 / st.cores;
    return r < 0.35 ? 'Relaxed' : r < 0.75 ? 'Steady' : r < 1 ? 'Busy' : 'Overloaded';
  }
  function span(seconds) {
    var m = Math.floor(seconds / 60);
    var h = Math.floor(m / 60);
    var d = Math.floor(h / 24);
    if (d) return d === 1 ? '1 day' : d + ' days';
    if (h) return h === 1 ? '1 hour' : h + ' hours';
    return m <= 1 ? 'a minute' : m + ' minutes';
  }
  // What a row says, and whether it needs a look.
  function statRows(st) {
    var rows = [];
    var load = st.load1 / st.cores;
    rows.push(['How busy', busyWord(st),
      'load ' + st.load1.toFixed(2) + ' across ' + st.cores + ' cores', load >= 1]);
    if (st.mem_used_pct != null) {
      rows.push(['Memory', Math.round(st.mem_used_pct) + '% in use', '', st.mem_used_pct >= 90]);
    }
    var low = st.disk_free_gb / st.disk_total_gb < 0.1;
    rows.push(['Storage', st.disk_free_gb.toFixed(0) + ' GB free',
      'of ' + st.disk_total_gb.toFixed(0) + ' GB', low]);
    if (st.temp_c != null) {
      var hot = st.temp_c >= 80;
      rows.push(['Temperature', Math.round(st.temp_c) + ' °C',
        hot ? 'Hot enough to slow itself down' : st.temp_c >= 70 ? 'Warm' : 'Normal', hot]);
    }
    if (st.uptime_s != null) rows.push(['Running for', span(st.uptime_s), '', false]);
    return rows;
  }
  function drawStats(id, st, missing) {
    var dl = $(id);
    dl.innerHTML = '';
    if (!st) {
      dl.appendChild(el('p', { class: 'stats-note', text: missing }));
      return;
    }
    statRows(st).forEach(function (row) {
      dl.appendChild(el('div', { class: row[3] ? 'warn' : null }, [
        el('dt', { text: row[0] }),
        el('dd', {}, [
          document.createTextNode(row[1]), row[2] ? el('small', { text: row[2] }) : null,
        ]),
      ]));
    });
    var age = (Date.now() - new Date(st.at)) / 1000;
    if (age > 180) {
      dl.appendChild(el('p', { class: 'stats-note',
        text: 'Last heard from ' + span(age) + ' ago. If that keeps growing, it may be off.' }));
    }
  }
  function needsLook(st) {
    return statRows(st).some(function (row) { return row[3]; });
  }
  function refreshHealth() {
    return call('/api/system').then(function (sys) {
      drawStats('st-screen', sys.screen,
        "It hasn't checked in yet. It sends an update once a minute.");
      drawStats('st-server', sys.server, '');
      var pi = sys.screen;
      var stale = !pi || (Date.now() - new Date(pi.at)) / 1000 > 180;
      // Quiet when all is well; only a problem earns a line on the button.
      $('hub-device').textContent = stale ? "Can't hear the screen"
        : needsLook(pi) || needsLook(sys.server) ? 'Needs a look' : '';
      call('/api/system/update').then(function (up) {
        if (!up) return;
        var tEl = $('up-title'), sEl = $('up-sub');
        if (tEl) {
          tEl.textContent = up.state === 'updating' ? 'Updating… (' + (up.step || 'in progress') + ')'
            : up.state === 'checking' ? 'Checking for updates…'
            : 'Update software';
        }
        if (sEl) {
          var details = [];
          if (up.current_version) details.push('v' + up.current_version);
          if (up.current_commit) details.push(up.current_commit);
          if (up.message) details.push(up.message);
          sEl.textContent = details.join(' · ');
        }
      }).catch(function () {});
    }).catch(function () {});
  }

  // ── Timer ─────────────────────────────────────────────────────────
  function remaining(t) {
    var s = Math.max(0, Math.round((new Date(t.fires_at) - Date.now()) / 1000));
    var m = Math.floor(s / 60);
    var h = Math.floor(m / 60);
    return h ? h + ':' + String(m % 60).padStart(2, '0') + ':' + String(s % 60).padStart(2, '0')
      : m + ':' + String(s % 60).padStart(2, '0');
  }

  $('timer-open').addEventListener('click', function () {
    var ticking = null;
    var sheet = openSheet('timer-tpl', function () { clearInterval(ticking); });
    var q = function (id) { return sheet.root.querySelector('#' + id); };
    var list = q('running');

    function drawRunning() {
      var mine = S.timers.filter(function (t) { return t.kind === 'timer'; });
      list.innerHTML = '';
      list.hidden = !mine.length;
      mine.forEach(function (t) {
        list.appendChild(el('li', {}, [
          el('span', { class: 'left' }, [
            el('b', { text: remaining(t) }), document.createTextNode(t.label),
          ]),
          t.source ? null : el('button', {
            type: 'button', class: 'pill', text: 'Cancel',
            onclick: function () {
              call('/api/timers/' + encodeURIComponent(t.id), 'DELETE')
                .then(loadTimers).catch(failed('cancel the timer'));
            },
          }),
        ]));
      });
    }
    function loadTimers() {
      return refreshTimers().then(drawRunning);
    }

    TIMER_MIN.forEach(function (m) {
      var b = el('button', {
        type: 'button', class: 'key',
        onclick: function () {
          var label = q('timer-label').value.trim() || 'Timer';
          call('/api/timers', 'POST', { seconds: m * 60, label: label })
            .then(function () { toast(label + ' started for ' + m + ' min'); return loadTimers(); })
            .catch(failed('start the timer'));
        },
      }, [document.createTextNode(String(m)), el('small', { text: 'min' })]);
      q('presets').appendChild(b);
    });
    q('timer-done').addEventListener('click', sheet.close);
    loadTimers().catch(function () {});
    ticking = setInterval(drawRunning, 1000);
    q('timer-label').focus();
  });

  // ── Add & Manage photos ──────────────────────────────────────────
  var photoCount = null;
  var photoList = [];
  var isManagingPhotos = false;

  function showPhotoCount() {
    if (photoCount === null) return;
    $('hub-photos').textContent = photoCount === 1 ? '1 photo' : photoCount + ' photos';
  }

  function createDeleteBadge() {
    var b = document.createElement('button');
    b.type = 'button';
    b.className = 'del-badge';
    b.setAttribute('aria-label', 'Delete photo');
    b.innerHTML =
      '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
        '<path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2' +
        'h4a2 2 0 0 1 2 2v2"></path>' +
        '<line x1="10" y1="11" x2="10" y2="17"></line>' +
        '<line x1="14" y1="11" x2="14" y2="17"></line>' +
      '</svg>';
    return b;
  }

  function renderPhotoGrid() {
    var grid = $('up-grid');
    grid.innerHTML = '';
    var hasPhotos = photoList.length > 0;
    $('recent-h').hidden = !hasPhotos;
    $('manage-photos-btn').hidden = !hasPhotos;

    if (!hasPhotos) {
      if (isManagingPhotos) setManagingPhotos(false);
      return;
    }

    photoList.sort(function (a, b) { return (b.uploaded_at || 0) - (a.uploaded_at || 0); });
    var items = isManagingPhotos ? photoList : photoList.slice(0, 9);

    items.forEach(function (p) {
      var li = el('li', { class: 'ok', 'data-name': p.name });
      var img = el('img', {
        alt: '', loading: 'lazy', src: '/api/photos/' + encodeURIComponent(p.name) + '/thumb',
      });
      li.appendChild(img);

      if (isManagingPhotos) {
        var badge = createDeleteBadge();
        badge.addEventListener('click', function (e) {
          e.stopPropagation();
          confirmDeletePhoto(p, li);
        });
        li.appendChild(badge);
        li.addEventListener('click', function () {
          confirmDeletePhoto(p, li);
        });
      }

      grid.appendChild(li);
    });
  }

  function setManagingPhotos(on) {
    isManagingPhotos = on;
    var btn = $('manage-photos-btn');
    var txt = $('manage-btn-text');
    var hint = $('manage-hint');
    var grid = $('up-grid');

    if (on) {
      btn.classList.add('active');
      btn.setAttribute('aria-pressed', 'true');
      txt.textContent = 'Done';
      hint.hidden = false;
      grid.classList.add('manage-mode');
    } else {
      btn.classList.remove('active');
      btn.setAttribute('aria-pressed', 'false');
      txt.textContent = 'Manage photos';
      hint.hidden = true;
      grid.classList.remove('manage-mode');
    }
    renderPhotoGrid();
  }

  $('manage-photos-btn').addEventListener('click', function () {
    setManagingPhotos(!isManagingPhotos);
  });

  function confirmDeletePhoto(photo, li) {
    var sheet = openSheet('photo-delete-tpl');
    var root = sheet.root;
    var img = root.querySelector('#del-photo-img');
    if (img) {
      img.src = '/api/photos/' + encodeURIComponent(photo.name) + '/thumb';
    }
    var confirmBtn = root.querySelector('#del-photo-confirm');
    var cancelBtn = root.querySelector('#del-photo-cancel');

    cancelBtn.addEventListener('click', sheet.close);
    confirmBtn.addEventListener('click', function () {
      sheet.close();
      executeDeletePhoto(photo, li);
    });
  }

  function executeDeletePhoto(photo, li) {
    if (!li || li.classList.contains('deleting')) return;

    playTrashcanAnimation(li, function () {
      photoList = photoList.filter(function (p) { return p.name !== photo.name; });
      if (photoCount !== null) {
        photoCount = photoList.length;
        showPhotoCount();
      }
      li.remove();
      if (photoList.length === 0) {
        $('recent-h').hidden = true;
        $('manage-photos-btn').hidden = true;
        $('manage-hint').hidden = true;
        if (isManagingPhotos) setManagingPhotos(false);
      }
    });

    call('/api/photos/' + encodeURIComponent(photo.name), 'DELETE')
      .then(function () {
        toast('Photo deleted');
      })
      .catch(function () {
        toast("Couldn't delete photo. Check connection and try again.");
        call('/api/photos').then(function (list) {
          photoList = list || [];
          renderPhotoGrid();
        }).catch(function () {});
      });
  }

  function playTrashcanAnimation(li, onComplete) {
    if (REDUCED.matches) {
      li.style.transition = 'opacity 150ms ease';
      li.style.opacity = '0';
      setTimeout(onComplete, 160);
      return;
    }

    li.classList.add('deleting');
    var overlay = el('div', { class: 'trash-overlay' });
    overlay.innerHTML =
      '<div class="trash-anim">' +
        '<div class="trash-lid">' +
          '<svg viewBox="0 0 32 10" fill="none" stroke="currentColor" stroke-width="2.5" ' +
            'stroke-linecap="round">' +
            '<line x1="2" y1="8" x2="30" y2="8"></line>' +
            '<path d="M12 8V3a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v5" stroke-width="2"></path>' +
          '</svg>' +
        '</div>' +
        '<div class="trash-body">' +
          '<svg viewBox="0 0 32 30" fill="none" stroke="currentColor" stroke-width="2.5" ' +
            'stroke-linecap="round" stroke-linejoin="round">' +
            '<path d="M5 2l2 24a3 3 0 0 0 3 3h12a3 3 0 0 0 3-3l2-24"></path>' +
            '<line x1="12" y1="8" x2="12" y2="22"></line>' +
            '<line x1="16" y1="8" x2="16" y2="22"></line>' +
            '<line x1="20" y1="8" x2="20" y2="22"></line>' +
          '</svg>' +
        '</div>' +
        '<div class="trash-burst">' +
          '<span></span><span></span><span></span><span></span>' +
        '</div>' +
      '</div>';

    li.appendChild(overlay);

    setTimeout(function () {
      li.classList.add('deleted-collapse');
    }, 450);

    setTimeout(function () {
      if (onComplete) onComplete();
    }, 720);
  }

  function sendPhoto(file) {
    var state = el('div', { class: 'state', text: 'Sending…' });
    // A Live Photo saved as a video: show its first frame.
    var video = file.type.indexOf('video/') === 0;
    var img = el(video ? 'video' : 'img', video ? {} : { alt: '' });
    img.src = URL.createObjectURL(file) + (video ? '#t=0.1' : '');
    if (video) { img.muted = true; img.playsInline = true; }
    var li = el('li', {}, [img, state]);
    $('up-grid').prepend(li);
    $('recent-h').hidden = false;
    $('manage-photos-btn').hidden = false;
    var form = new FormData();
    form.append('file', file);
    return fetch('/api/photos', { method: 'POST', body: form })
      .then(function (r) {
        if (r.ok) {
          li.className = 'ok';
          return r.json().then(function (photo) {
            photoList.unshift(photo);
            if (photoCount !== null) { photoCount = photoList.length; showPhotoCount(); }
            li.setAttribute('data-name', photo.name);
            if (isManagingPhotos) {
              var badge = createDeleteBadge();
              badge.addEventListener('click', function (e) {
                e.stopPropagation();
                confirmDeletePhoto(photo, li);
              });
              li.appendChild(badge);
              li.addEventListener('click', function () {
                confirmDeletePhoto(photo, li);
              });
            }
            return true;
          });
        }
        li.className = 'err';
        state.textContent = r.status === 409 ? 'Already there'
          : r.status === 413 ? 'Over 10 seconds'
          : r.status === 415 ? 'Not a photo' : "Didn't send";
        return false;
      })
      .catch(function () {
        li.className = 'err';
        state.textContent = 'No connection';
        return false;
      });
  }
  $('up-file').addEventListener('change', function () {
    var input = this;
    var files = Array.prototype.slice.call(input.files || []);
    if (!files.length) return;
    var pick = $('up-pick');
    var added = 0;
    pick.classList.add('busy');
    $('up-done').textContent = '';
    var chain = Promise.resolve();
    files.forEach(function (f, i) {
      chain = chain.then(function () {
        $('up-t').textContent = 'Sending ' + (i + 1) + ' of ' + files.length;
        $('up-s').textContent = 'Keep this page open';
        return sendPhoto(f).then(function (ok) { if (ok) added++; });
      });
    });
    chain.then(function () {
      pick.classList.remove('busy');
      $('up-t').textContent = 'Add more';
      $('up-s').textContent = 'From this phone, as many as you like';
      input.value = '';
      $('up-done').textContent = added
        ? (added === 1 ? '1 photo added' : added + ' photos added') + ' to the slideshow.'
        : 'Nothing new was added.';
      if (photoCount !== null) { photoCount += added; showPhotoCount(); }
    });
  });

  // ── Start ─────────────────────────────────────────────────────────
  Promise.all([
    call('/api/display'),
    null,
    call('/api/themes'),
    call('/api/cards'),
    call('/api/control').catch(function () { return { pin_required: true }; }),
    call('/api/now-showing').catch(function () { return {}; }),
  ]).then(function (r) {
    SC.snapshot = !!r[4].snapshot;
    r[3].forEach(function (c) { S.cards[c.id] = c; });
    S.photo = r[5] && r[5].photo ? r[5].photo.name : null;
    S.display = r[0];
    // Old links named a screen: there is only the one now.
    if (location.search) history.replaceState(null, '', '/menu' + location.hash);
    S.themes = r[2].themes;
    S.pinRequired = r[4].pin_required;
    if (!S.pinRequired) {
      $('restart-lede').textContent = 'Both come back on their own afterwards.';
    }
    return refreshView();
  }).then(function () {
    renderAll();
    setDarkMode(getSavedDarkMode(), false);
    $('loading').hidden = true;
    $('app').hidden = false;
    route();
    if (SC.snapshot) startLive();
    refreshTimers();
    checkAlarm();
    loadAlarms();
    refreshHealth();
    var darkToggle = $('dark-toggle');
    if (darkToggle) darkToggle.addEventListener('click', cycleDarkMode);
    if (window.matchMedia) {
      window.matchMedia('(prefers-color-scheme: dark)').addEventListener('change', function () {
        if (document.documentElement.getAttribute('data-color-mode') === 'system') {
          setDarkMode('system', false);
        }
      });
    }
    if (window.navigator.standalone) {
      document.addEventListener('click', function (e) {
        var a = e.target.closest('a');
        if (a && a.getAttribute('href') && a.getAttribute('href').startsWith('#')) {
          return;
        }
        var sameHost = a && a.href && a.hostname === window.location.hostname;
        if (sameHost && !a.target && !a.hasAttribute('download')) {
          e.preventDefault();
          window.location.href = a.href;
        }
      }, false);
    }
    call('/api/photos').then(function (list) {
      photoList = list || [];
      photoCount = photoList.length;
      showPhotoCount();
      renderPhotoGrid();
    }).catch(function () {});
    setInterval(function () {
      if (document.hidden) return;
      refreshTimers();
      checkAlarm();
      loadAlarms();
    }, 15000);
    setInterval(function () {
      var c = document.querySelector('.tile.clock span');
      if (c) c.textContent = clockText();
    }, 15000);
  }).catch(function (e) {
    if (e.message === 'screens') return;
    $('loading').textContent = e.message === 'no screen'
      ? 'No screen is set up yet. Open the display once, then scan its code again.'
      : "Can't reach the screen. Make sure this phone is on the home Wi-Fi, then reload.";
  });
})();
