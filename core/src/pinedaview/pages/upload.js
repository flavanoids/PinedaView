// SPDX-License-Identifier: Apache-2.0
  var input = document.querySelector('input');
  var pick = document.getElementById('pick');
  var grid = document.getElementById('grid');
  var done = document.getElementById('done');
  var added = 0;

  input.addEventListener('change', async function () {
    var files = Array.prototype.slice.call(input.files || []);
    if (!files.length) return;
    pick.classList.add('busy');
    pick.firstChild.textContent = 'Uploading…';

    for (var i = 0; i < files.length; i++) {
      await send(files[i]);
    }

    pick.classList.remove('busy');
    pick.firstChild.textContent = 'Choose more';
    input.value = '';
    done.hidden = false;
    done.textContent = added + (added === 1 ? ' photo added.' : ' photos added.');
  });

  function send(file) {
    var li = document.createElement('li');
    // A Live Photo saved as a video: show its first frame.
    var video = file.type.indexOf('video/') === 0;
    var img = document.createElement(video ? 'video' : 'img');
    img.src = URL.createObjectURL(file) + (video ? '#t=0.1' : '');
    if (video) { img.muted = true; img.playsInline = true; }
    var state = document.createElement('div');
    state.className = 'state';
    state.textContent = '…';
    li.appendChild(img);
    li.appendChild(state);
    grid.appendChild(li);

    var form = new FormData();
    form.append('file', file);
    return fetch('/api/photos', { method: 'POST', body: form })
      .then(function (r) {
        if (r.ok) { li.className = 'ok'; added++; return; }
        li.className = 'err';
        state.textContent = r.status === 409 ? 'already added'
          : r.status === 413 ? 'over 10 s'
          : r.status === 415 ? 'not an image'
          : 'failed (' + r.status + ')';
      })
      .catch(function () { li.className = 'err'; state.textContent = 'no connection'; });
  }
