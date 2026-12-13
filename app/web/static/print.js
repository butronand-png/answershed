// El botón "Download PDF" del reporte: abre el diálogo de imprimir del navegador, donde se elige "Guardar como PDF".
// Empieza oculto (hidden) y solo se muestra si este archivo carga, para que sin JS no quede un botón que no hace nada.
document.addEventListener("DOMContentLoaded", () => {
  const button = document.getElementById("print-report");
  if (!button) return;
  button.hidden = false;
  button.addEventListener("click", () => window.print());
});
