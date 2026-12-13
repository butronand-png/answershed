// El captcha del tablero de feedback: el build "external" del widget de ALTCHA no trae sus workers, así que aquí se
// registra el de PBKDF2/SHA-256 (el algoritmo de los retos de /altcha/challenge), servido desde el propio sitio.
// Corre después de altcha.min.js (los dos con defer, en orden) y antes de que alguien marque la casilla.
(function () {
  "use strict";
  if (!window.$altcha) return;
  window.$altcha.algorithms.set("PBKDF2/SHA-256", function () {
    return new Worker("/static/vendor/altcha-pbkdf2.js");
  });
})();
