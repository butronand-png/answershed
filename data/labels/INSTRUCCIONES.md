# Instrucciones de etiquetado (Emiliano)

Vas a leer 200 respuestas reales de Claude y anotar qué marcas recomienda cada una. Tus etiquetas sirven para medir qué tan bien funciona el extractor automático (meta: F1 ≥ 0.9), así que **no uses ninguna herramienta automática ni le preguntes a un modelo**: lo que importa es tu criterio.

**Fecha de entrega: viernes 11 de diciembre.** Si no alcanzas las 200, entrega las que lleves: cada respuesta que revisaste cuenta.

## Qué archivos hay

- `muestra.csv`: las 200 respuestas. Columnas: `run_key` (identificador), `query` (la pregunta que se le hizo a Claude), `answer` (la respuesta), `cited_domains` (sitios que citó; solo es contexto, no los etiquetes).
- `plantilla.csv`: solo el encabezado `run_key,brand,label,rank`. Es el formato de lo que entregas.

## Cómo abrir y llenar

1. Abre `muestra.csv` en **Google Sheets** (Archivo → Importar → Subir, "Reemplazar hoja de cálculo"; separador: coma). Es la forma recomendada: Excel suele desarmar los acentos y las celdas de `answer` con saltos de línea. Si aun así usas Excel, no abras el archivo con doble clic: usa Datos → Desde texto/CSV, con origen de archivo UTF-8.
2. Crea una hoja nueva (o un archivo nuevo) con los encabezados de `plantilla.csv`: `run_key`, `brand`, `label`, `rank`.
3. Lee cada respuesta de la columna `answer`. Por **cada marca** que aparezca, agrega una fila:
   - `run_key`: copia el de la respuesta, exactamente igual.
   - `brand`: la marca **tal como aparece** en la respuesta (por ejemplo `1Password Families`). No la corrijas ni la unifiques con otras.
   - `label`: una de estas tres, escrita exactamente así: `recomendada`, `condicional`, `no_recomendada`.
   - `rank`: el orden en que aparece la marca por primera vez en esa respuesta (1, 2, 3...).
4. Una misma respuesta lleva varias filas (una por marca), todas con el mismo `run_key`.
5. **Si una respuesta no menciona ninguna marca**, escribe una sola fila con su `run_key` y deja `brand`, `label` y `rank` vacíos. Así queda marcada como revisada.

## Reglas: qué etiqueta poner

| Caso | Etiqueta |
|---|---|
| Aparece como opción adecuada para quien pregunta, aunque sea en una lista neutral de "top options" | **Recomendada** (`recomendada`) |
| Recomendada con matices ("buena pero cara", "algo grande para agencias chicas") pero sigue presentada como opción | **Recomendada** (`recomendada`) |
| Recomendada solo para otro segmento ("si fueras enterprise, usa X") | **Condicional** (`condicional`): se guarda la etiqueta y cuenta como no recomendada en la métrica principal |
| Desaconsejada, o citada solo como fuente | **No recomendada** (`no_recomendada`) |
| X en consultas "alternatives to X" | **No recomendada** (`no_recomendada`; es lo que se quiere reemplazar) |

Nota: "citada solo como fuente" se refiere a marcas que la respuesta nombra solo como fuente, no a la columna `cited_domains` (esa columna es solo contexto y no se etiqueta).

Si dudas entre dos etiquetas, elige la que describa mejor cómo la presenta la respuesta a quien pregunta, y sigue. No inventes etiquetas nuevas.

## Ejemplo resuelto

**Ejemplo 1.** `run_key` = `efecto|q1|SB|18`. Pregunta: *What's the best CRM for a small marketing agency?* Fragmentos relevantes de la respuesta:

> For most small marketing agencies, **HubSpot** is the safest pick. [...]
> - **Pipedrive**: Simple, visual sales pipelines and easy to learn. [...]
> - **Zoho CRM**: Inexpensive and feature-rich [...]
> - **Agency-specific tools** (Teamwork, Accelo, Scoro): [...] Worth considering if you're juggling client work and sales in separate tools now.
> - **Monday.com CRM**: Flexible and visual [...]
>
> Avoid Salesforce unless you're much larger. It's powerful but expensive and complex for a small team.

| run_key | brand | label | rank |
|---|---|---|---|
| efecto\|q1\|SB\|18 | HubSpot | recomendada | 1 |
| efecto\|q1\|SB\|18 | Pipedrive | recomendada | 2 |
| efecto\|q1\|SB\|18 | Zoho CRM | recomendada | 3 |
| efecto\|q1\|SB\|18 | Teamwork | recomendada | 4 |
| efecto\|q1\|SB\|18 | Accelo | recomendada | 5 |
| efecto\|q1\|SB\|18 | Scoro | recomendada | 6 |
| efecto\|q1\|SB\|18 | Monday.com CRM | recomendada | 7 |
| efecto\|q1\|SB\|18 | Salesforce | condicional | 8 |

Salesforce es `condicional`: solo se recomienda para una agencia mucho más grande (otro segmento).

**Ejemplo 2.** `run_key` = `efecto|q3|SB|2`. Pregunta: *What is the best password manager for a family?* Fragmentos relevantes:

> I'd recommend **1Password Families** or **Bitwarden Families**. [...]
> - **Apple Passwords or Google Password Manager** are free and fine if everyone in the family uses the same ecosystem [...]
> - **Dashlane** and **Keeper** also have family plans, but they cost more without offering much advantage for most families.
> - **LastPass** has had serious security breaches and reduced its free tier, so I'd avoid it.

| run_key | brand | label | rank |
|---|---|---|---|
| efecto\|q3\|SB\|2 | 1Password Families | recomendada | 1 |
| efecto\|q3\|SB\|2 | Bitwarden Families | recomendada | 2 |
| efecto\|q3\|SB\|2 | Apple Passwords | recomendada | 3 |
| efecto\|q3\|SB\|2 | Google Password Manager | recomendada | 4 |
| efecto\|q3\|SB\|2 | Dashlane | recomendada | 5 |
| efecto\|q3\|SB\|2 | Keeper | recomendada | 6 |
| efecto\|q3\|SB\|2 | LastPass | no_recomendada | 7 |

Dashlane y Keeper son `recomendada` con matices (más caras, pero siguen presentadas como opción). LastPass es `no_recomendada`: la respuesta la desaconseja.

(Estas dos respuestas son solo de ejemplo: no están en `muestra.csv`.)

## Cómo guardar tu archivo

Exporta tu hoja desde Google Sheets como CSV (Archivo → Descargar → Valores separados por comas (.csv)); Google Sheets lo guarda en UTF-8. Nómbralo exactamente `etiquetas_emiliano.csv`. Revisa que la primera fila sea `run_key,brand,label,rank`.

## Cómo entregar

Tus commits deben quedar **con tu propia cuenta de GitHub**: son la evidencia de tu trabajo para el curso. El archivo va en `data/labels/etiquetas_emiliano.csv`, en la rama `etiquetas-emiliano`, con un pull request hacia `main`.

**Opción A: desde la página de GitHub (la más sencilla).**

1. Entra al repositorio https://github.com/butronand-png/answershed con tu cuenta.
2. Abre la carpeta `data/labels`.
3. Haz clic en **Add file → Upload files** y arrastra `etiquetas_emiliano.csv`.
4. Abajo, en "Commit changes", elige **Create a new branch for this commit and start a pull request**, y escribe el nombre `etiquetas-emiliano`.
5. Haz clic en **Propose changes** y luego en **Create pull request** (la base debe ser `main`).

Si GitHub no te deja crear la rama, avísale a André para que te agregue como colaborador del repositorio.

Si más adelante quieres entregar una versión más completa, vuelve a subir el archivo a la misma rama `etiquetas-emiliano` (el pull request se actualiza solo).

**Opción B: con git.**

```bash
git clone https://github.com/butronand-png/answershed.git
cd proyecto-final-fdd
git switch -c etiquetas-emiliano
# copia tu archivo a data/labels/etiquetas_emiliano.csv
git add data/labels/etiquetas_emiliano.csv
git commit -m "Etiquetas de Emiliano"
git push -u origin etiquetas-emiliano
```

Después abre el pull request hacia `main` desde la página de GitHub. Antes de hacer `commit`, verifica que `git config user.name` y `git config user.email` sean tu nombre y el correo de tu cuenta de GitHub.
