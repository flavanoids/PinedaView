// SPDX-License-Identifier: Apache-2.0
  var $ = function (id) { return document.getElementById(id); };
  var params = new URLSearchParams(location.search);
  var next = params.get('next') || '/menu';
  if (next.charAt(0) !== '/' || /^\/[\/\\]/.test(next)) next = '/menu';

  var ua = navigator.userAgent;
  var tablet = /iPad|Tablet/.test(ua) || (/Android/.test(ua) && !/Mobile/.test(ua));
  var kind = tablet ? 'tablet'
    : /iPhone|Android|Mobile/.test(ua) ? 'phone' : 'computer';
  document.querySelector('.this').textContent = 'this ' + kind;
  if (params.get('old')) $('old').hidden = false;

  var input = $('digits');
  var box = $('code');
  var cells = box.querySelectorAll('.cell');
  var busy = false;

  function show(id) {
    ['enter', 'joined'].forEach(function (s) { $(s).hidden = s !== id; });
    var h = $(id).querySelector('h1');
    if (id !== 'enter') h.focus({ preventScroll: true });
  }

  function paint() {
    var v = input.value;
    cells.forEach(function (c, i) {
      var was = c.textContent;
      c.textContent = v.charAt(i);
      c.classList.toggle('full', !!v.charAt(i) && !was);
      c.classList.toggle('at', i === Math.min(v.length, 5));
    });
  }

  function wrong(text) {
    $('enter-msg').textContent = text;
    box.classList.remove('wrong');
    void box.offsetWidth;
    box.classList.add('wrong');
    input.value = '';
    paint();
    input.focus();
  }

  function send(code) {
    busy = true;
    box.classList.add('checking');
    $('enter-msg').textContent = 'Checking…';
    fetch('/api/pair', {
      method: 'POST',
      headers: { 'content-type': 'application/json' },
      body: JSON.stringify({ code: code }),
    })
      .then(function (r) { return r.json().then(function (b) { return [r.status, b]; }); })
      .then(function (res) {
        var b = res[1];
        if (res[0] === 200) {
          input.blur();
          show('joined');
          setTimeout(function () { location.replace(next); }, 1100);
          return;
        }
        if (b.result === 'wrong') {
          wrong(b.tries_left === 1
            ? "That doesn't match the code. One try left on it."
            : "That doesn't match the code. Check the numbers and try again.");
        } else if (b.result === 'used') {
          wrong('Someone else just used that code. Ask Antigua for a new one for this '
            + kind + '.');
        } else {
          wrong('That code has run out. Ask Antigua to show the pairing code again.');
        }
      })
      .catch(function () {
        wrong("Can't reach the screen. Check that you're on the home Wi-Fi.");
      })
      .finally(function () { busy = false; box.classList.remove('checking'); });
  }

  input.addEventListener('input', function () {
    input.value = input.value.replace(/\D/g, '').slice(0, 6);
    paint();
    if (input.value.length === 6 && !busy) send(input.value);
  });
  input.addEventListener('focus', paint);
  input.addEventListener('blur', function () {
    cells.forEach(function (c) { c.classList.remove('at'); });
  });
  box.addEventListener('animationend', function () { box.classList.remove('wrong'); });
