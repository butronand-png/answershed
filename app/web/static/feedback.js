/* El voto del tablero de feedback: un voto por navegador, sin cookies.
   Guarda un token aleatorio (crypto.randomUUID) en localStorage, lo copia al campo oculto `voter` de cada botón de
   voto (también al botón nuevo que HTMX pone tras votar) y pregunta por POST qué ideas ya votó este navegador, para
   marcarlas. El servidor solo guarda el hash del token. Sin localStorage o sin randomUUID (una página que no es
   HTTPS) el campo queda vacío y el voto cuenta por red, igual que sin JavaScript. */
(function () {
  "use strict";

  var KEY = "answershed-voter";
  var FORMAT = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

  function voterToken() {
    try {
      var token = window.localStorage.getItem(KEY);
      if (!token || !FORMAT.test(token)) {
        token = window.crypto.randomUUID();
        window.localStorage.setItem(KEY, token);
      }
      return token;
    } catch (e) {
      return "";
    }
  }

  var token = voterToken();

  function fill(root) {
    if (!token || !root || !root.querySelectorAll) {
      return;
    }
    var inputs = root.querySelectorAll('input[name="voter"]');
    for (var i = 0; i < inputs.length; i++) {
      inputs[i].value = token;
    }
  }

  function markVoted(ids) {
    for (var i = 0; i < ids.length; i++) {
      var button = document.querySelector('.idea-vote[data-idea="' + Number(ids[i]) + '"] button');
      if (button) {
        button.classList.add("voted");
        button.setAttribute("aria-pressed", "true");
      }
    }
  }

  fill(document);
  document.addEventListener("htmx:load", function (event) {
    fill((event.detail && event.detail.elt) || event.target);
  });

  if (token && document.querySelector(".idea-vote")) {
    window.fetch("/feedback/my-votes", {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: "voter=" + encodeURIComponent(token)
    }).then(function (response) {
      return response.ok ? response.json() : { ids: [] };
    }).then(function (data) {
      markVoted(data.ids || []);
    }).catch(function () {
      /* Sin la marca de "ya votaste" el botón sigue funcionando: el siguiente clic lo dice. */
    });
  }
})();
