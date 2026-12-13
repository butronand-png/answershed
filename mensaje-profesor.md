# Borrador: mensaje al profesor

> Revísalo antes de enviarlo. Actualizado el 9 de diciembre con el alcance aprobado.

---

**Asunto:** Fuentes de Datos – autorización del tema del proyecto final

Profesor, buen día.

Le escribo para pedirle que autorice el tema de nuestro proyecto final (equipo: André Butrón y Emiliano Millán).

**Tema.** Un producto web (SaaS) que mide de qué páginas web depende la recomendación de marcas de un asistente de IA. Para una pregunta de compra como "best CRM for small agencies", el sistema le pregunta lo mismo cientos de veces a Claude por su API con búsqueda web:
- primero sin cambios;
- luego bloqueando una por una las fuentes que lee, con el filtro de dominios de la API oficial;
- y con dominios placebo como control.

Así mide qué fuentes cambian de verdad la recomendación y cuáles solo aparecen. El contexto es la teoría del internet muerto: si unas pocas páginas deciden lo que recomienda la IA, hay un incentivo para llenar la web de contenido hecho para ella.

**Datos.** Todos son reales: miles de corridas contra la API de Claude. Una prueba piloto del 3 de diciembre (1,110 corridas) ya mostró efectos de hasta 78 puntos porcentuales al bloquear fuentes.

**Entregable.** Un repositorio público con licencia MIT y Docker Compose, con cuatro servicios: web, worker, Postgres y Redis como cola de trabajos. Incluye:
- un estudio público sobre CRMs;
- un modo de repetición con datos grabados, para que la demo funcione sin internet.

Usa temas del curso: APIs, concurrencia con límite de tasa, cola de trabajos, SQL y Docker. Repositorio: https://github.com/butronand-png/answershed

**Preguntas:**
1. ¿Autoriza el tema?
2. ¿Habrá internet en el aula durante la demo del 16 de diciembre?

Gracias.

André Butrón
