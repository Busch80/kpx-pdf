(function () {
  'use strict';

  var ua = navigator.userAgent || '';
  var istIOS =
    /iPad|iPhone|iPod/.test(ua) ||
    (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
  var istSafari =
    /Safari/.test(ua) &&
    !/Chrome|Chromium|CriOS|Edg|EdgiOS|OPR|Opera|Android|Firefox|FxiOS/.test(ua);

  var hinweis = document.getElementById('safari-hinweis');
  if (!hinweis) {
    return;
  }
  if (istIOS || istSafari) {
    hinweis.hidden = false;
  }
})();
