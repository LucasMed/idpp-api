# IDPP First Vertical Invoice Flow
Objective: Deliver a locally runnable internal invoice-processing flow with traceable, reviewable results.
Branch: `feature/idpp-first-vertical-t5` | Delivery strategy: `ask-on-risk` | Chain strategy: `feature-branch-chain` | Tests: `pytest` | Static checks: `ruff`

## Specs

### S1 — Initial product scope
User requirements:
> "Para el MVP vamos a tomar como usuario inicial a un equipo interno de cuentas por pagar."
> "El flujo principal será: carga de factura, procesamiento automático, extracción de información, validación y revisión humana de los casos que lo requieran."
> "Queremos mantener abierta la posibilidad de evolucionar hacia una plataforma multi-organización para clientes externos, pero no incorporaremos esa complejidad en el MVP."

Acceptance:
- One internal accounts-payable workflow can process a single uploaded invoice end to end.
- No multi-organization behavior is added.

### S2 — Local authentication, sessions, and roles
User requirements:
> "Cada usuario tendrá un identificador interno único y una cuenta propia."
> "Las contraseñas deberán almacenarse utilizando un algoritmo seguro de hashing, preferentemente Argon2id."
> "El backend será responsable de autenticar al usuario y establecer su identidad durante cada operación."
> "El actor_id de los eventos de auditoría y las correcciones deberá derivarse de la identidad autenticada en el servidor. Nunca debe aceptarse como identidad confiable un valor arbitrario enviado por el cliente."
> "Diferenciar actores humanos y actores del sistema para registrar correctamente las operaciones automáticas."
> "Mantener una distinción básica entre administradores y revisores."
> "Apruebo utilizar sesiones revocables del lado del servidor mediante cookies HttpOnly, Secure y SameSite."
> "La sesión debe validarse en el servidor en cada solicitud autenticada."
> "La cookie no debe ser accesible desde JavaScript."
> "Debe existir revocación de sesiones al cerrar sesión y deshabilitar una cuenta."
> "Las operaciones que modifican información deben contar con protección CSRF adecuada."
> "La identidad del actor debe derivarse exclusivamente de la sesión validada."
> "No incorporar JWT para la autenticación del navegador ni OIDC/SSO en el MVP."
> "admin: puede gestionar cuentas y realizar todas las operaciones sobre facturas."
> "reviewer: puede cargar, procesar, consultar, corregir y revisar facturas, pero no gestionar cuentas ni roles."
> "Aplicar denegación por defecto."
> "Evitar que se pueda deshabilitar o degradar accidentalmente la última cuenta administradora activa."

Acceptance:
- Protected requests derive the actor and role from a valid server-side session.
- CSRF-protected mutations reject missing or invalid tokens.
- Reviewer access to account/role management is denied server-side.
- Disabling a session or account revokes subsequent authenticated access.
- The last active administrator cannot be disabled or demoted.

### S3 — Document intake and text routing
User requirements:
> "El MVP debe aceptar tanto PDFs con texto nativo como facturas escaneadas e imágenes (JPG/JPEG/PNG)."
> "PDFs con texto nativo: extraer directamente el texto, evitando OCR."
> "PDFs escaneados: detectar que no existe texto útil y ejecutar OCR."
> "Imágenes: ejecutar OCR."
> "Documentos ilegibles o con extracción insuficiente: marcarlos para revisión humana, sin completar información mediante suposiciones."
> "Los originales deben almacenarse fuera del directorio público de la aplicación."
> "Calcular SHA-256 sobre los bytes exactos recibidos."
> "Persistir en PostgreSQL la referencia al objeto, nombre original, tamaño, MIME type y hash."
> "Utilizar identificadores internos únicos para los archivos, sin confiar en nombres o rutas proporcionados por el usuario."
> "Validar tamaño, extensión y contenido real del archivo."
> "Evitar sobrescrituras accidentales."
> "Mantener la posibilidad de incorporar almacenamiento S3-compatible en el futuro sin acoplar el dominio al filesystem local."
> "No incorporar MinIO, S3 ni infraestructura adicional en esta etapa."
> "Apruebo un tamaño máximo de 25 MiB por documento para T2, configurable mediante variables de entorno y con ese valor como predeterminado."
> "Verificar el límite durante la recepción del archivo, evitando cargar archivos arbitrariamente grandes en memoria."
> "Rechazar excesos con HTTP 413."
> "No confiar exclusivamente en el MIME type declarado por el cliente."
> "Garantizar que los errores durante la ingesta no dejen archivos parciales o registros inconsistentes."
> "Persistir el texto extraído por página y los fragmentos de evidencia en PostgreSQL."
> "Trazabilidad por página: conservar número de página, texto extraído, método utilizado (pdf_text u ocr), motor y versión cuando corresponda."
> "Evidencia: guardar referencias a página, coordenadas normalizadas, texto fuente y tipo de extracción. No inventar coordenadas para extracción directa de PDF si no están disponibles."
> "Datos sensibles: no registrar texto completo en logs, errores ni mensajes de diagnóstico. El acceso debe quedar sujeto a la autorización existente."
> "Permitir que T4 consulte la evidencia sin volver a procesar el archivo original."

Acceptance:
- Native-text PDFs use direct text extraction without invoking OCR.
- Scanned PDFs and supported images use Tesseract 5.5.5.
- Missing or unusable text is not fabricated and produces a reviewable state.
- Uploads are streamed and bounded to 25 MiB by default; oversize requests return HTTP 413.
- Detected content type and allowed extension must agree; client-declared MIME alone is not authoritative.
- Storage keys are server-generated and cannot be influenced by the supplied filename.
- Files are private, never served as static public assets, and are not overwritten.
- PostgreSQL metadata and the SHA-256 digest are verified against the exact stored bytes.
- Failed ingestion leaves no partial file or inconsistent document record.
- Extracted page text and evidence are persisted in PostgreSQL per processing run and are available to downstream extraction without reopening the original.
- OCR evidence includes page and normalized region coordinates when available; native PDF text never receives invented coordinates.
- Upload processing covers text PDFs, scanned PDFs, and supported images using the approved native-text/OCR route.

### S4 — Invoice fields and structured extraction
User requirements:
> "El alcance incluirá identificación del emisor y comprobante, fechas, clasificación fiscal (clases A, B, C, E y T), variantes y leyendas relevantes, moneda, importes e impuestos discriminados cuando estén disponibles."
> "Para el MVP alcanza con extraer datos de cabecera y totales. Dejaremos las partidas individuales fuera del alcance inicial."
> "Mantener el proveedor LLM desacoplado de la lógica de dominio."
> "Utilizar salidas estructuradas y validación de esquema mediante Pydantic."
> "qwen3.5:4b mediante Ollama"
> "El LLM propone valores; las validaciones deterministas controlan su aceptación."
> "Cada campo debe conservar evidencia verificable. El modelo no puede inventar páginas, coordenadas ni fragmentos de origen."
> "Una vez cerrada esa verificación, T4 debería concentrarse en la clasificación y extracción estructurada de campos con el LLM, utilizando la evidencia persistida por T3."
> "El riesgo que identificaste —el nuevo formato persistido de páginas y evidencias— merece atención: T4 debe consumir ese contrato, no duplicar la extracción ni acoplarse a detalles internos de Tesseract o pypdf."
> "El PDF mixto con una página OCR vacía sí merece atención en T4: hay que determinar cómo consumir resultados parciales sin confundir una página sin texto con una extracción completa y confiable."

Acceptance:
- Structured output is schema-validated before persistence.
- Every proposed field must resolve to source evidence produced by native text extraction or OCR.
- Model output cannot create page numbers, coordinates, or source text.
- No line-item extraction or fiscal decision-making is added.
- T4 consumes persisted per-run evidence without repeating PDF/OCR extraction or coupling to Tesseract or pypdf internals.
- T4 distinguishes partial page evidence from a complete, reliable extraction and provides recoverable terminal outcomes.

### S5 — Per-field outcomes, validation, and human review
User requirements:
> "Diferenciar los estados `accepted`, `needs_review` y `not_found`."
> "Los campos ausentes, ambiguos o inválidos deben poder derivarse a revisión humana."
> "Los importes deben pasar validaciones deterministas de formato y coherencia antes de aceptarse."
> "La confianza del OCR debe conservarse como metadato, pero nunca utilizarse como único criterio de aceptación."

Acceptance:
- Each field has one of the three named states.
- A field is accepted only after deterministic validation and evidence checks.
- Invalid, ambiguous, or absent fields remain reviewable and are never silently guessed.
- Monetary values use decimal-safe representations and deterministic format/coherence checks.

### S6 — Relational persistence, versioning, and audit
User requirements:
> "`documents`: documentos originales y metadatos de integridad."
> "`processing_runs`: ejecuciones independientes y versionadas del pipeline."
> "`extracted_fields`: resultados individuales por campo."
> "`validation_results`: resultados de validaciones."
> "`audit_events`: historial de acciones y modificaciones relevantes."
> "Cada reprocesamiento genera una nueva ejecución, sin sobrescribir resultados anteriores."
> "Las correcciones humanas preservan el valor originalmente extraído."
> "Debe poder identificarse quién realizó una corrección y cuándo."
> "Las correcciones y eventos de auditoría dentro de una misma transacción."
> "Vinculación por ejecución: cada página y fragmento debe pertenecer a un processing_run. Un reprocesamiento genera nuevos registros, sin sobrescribir los anteriores."
> "Mantener la relación con documento, ejecución y campos extraídos."

Acceptance:
- Reprocessing and human corrections create a new linked result version.
- Prior extracted fields and validations remain unchanged.
- Human corrections preserve the extracted original and record authenticated actor, time, action, and version references atomically.
- Extracted pages and evidence fragments belong to one processing run; a later run creates new records and preserves earlier extraction versions.

### S7 — Integrity and provenance
User requirements:
> "SHA-256 para documentos originales y snapshots."
> "Canonicalización determinista y versionada para los resultados estructurados."
> "Importes serializados como cadenas decimales, evitando problemas de precisión de punto flotante."
> "Evidencia: mantener referencias al documento original y a los fragmentos utilizados para justificar los campos extraídos."
> "Verificación reproducible de hashes."
> "La garantía inicial será detección verificable de alteraciones e historial de trazabilidad, no inmutabilidad ni protección frente a administradores con acceso directo a la base de datos."
> "No incorporar blockchain, firmas digitales ni almacenamiento inmutable en esta etapa."
> "Integridad: incluir páginas y fragmentos en el snapshot canónico y su hash, según las reglas ya definidas."
> "El hash permite detectar alteraciones en el contenido persistido."
> "Retención: no incorporar borrado automático ni políticas de retención sin una decisión explícita posterior."
> "No agregaría cifrado a nivel de campo, almacenamiento externo ni mecanismos de inmutabilidad en este incremento; los revisaremos si aparece una necesidad concreta."

Acceptance:
- Original bytes, extraction snapshots, validation snapshots, and run metadata have versioned SHA-256 digests.
- Verification recomputes digests from canonical data and detects mismatches.
- Product claims describe tamper detection, not immutability or protection against privileged database access.
- The canonical extraction snapshot and digest cover persisted page text and evidence fragments bound to the processing run.
- Diagnostics and logs do not include complete extracted text; no automatic deletion or retention policy is introduced.

### S8 — Evaluation and non-goals
User requirements:
> "Evaluar exactitud por campo, validez estructural, latencia y consumo de recursos utilizando nuestro dataset."
> "No considerar el modelo validado para producción por el solo hecho de completar el flujo."
> "No incorporar todavía OIDC, SSO ni un sistema complejo de autorización."
> "No incorporar blockchain, firmas digitales ni almacenamiento inmutable en esta etapa."

Acceptance:
- A bounded dataset measures per-field accuracy, schema validity, latency, and resource use for both text and OCR routes.
- Reports state the tested dataset and limitations; no production-accuracy claim is inferred from a passing flow.
- Deferred capabilities above remain out of scope.

## Tasks
- T0 — Initialize Git-backed Python/PostgreSQL project configuration, local database service, and ODD tracking; linked S1-S8; route: inline (project setup); status: completed; commit: `393727b`.
- T1 — Local accounts, revocable sessions, CSRF, RBAC, authenticated audit actors, and administrator safeguards; linked S2/S6; route: inline (sequential security slice; no parallel writer trigger); status: completed; commit: `63d68aa`.
- T2 — Document intake, bounded private filesystem storage, original-byte hash, metadata, and processing-run foundation; linked S1/S3/S6/S7; route: inline (sequential); status: completed; commits: `a803ee7`, `c2f2dae`.
- T3 — Native PDF text extraction and Tesseract 5.5.5 OCR routing with page/region evidence; linked S3/S4/S6/S7; route: inline (sequential); status: completed; implementation commit: `60e7ca0`; follow-ups: `a87c624`, `6ff4d6b`.
- T4 — Ollama/Qwen3.5:4b provider boundary and Pydantic structured extraction constrained to persisted page evidence, including partial-page outcomes; linked S3/S4/S8; route: inline (sequential); status: complete; risk: items 2 and 3 (invoice-text egress, API status contract); commits: `1624b8c`, `5259221` (redirect hardening), `ad3d63c` (thinking-disable fix); real local inference verified.
- T5 — Deterministic field/amount validation, review states, versioned corrections, audit events, canonical hashes, and verification; linked S5/S6/S7; route: inline (sequential); status: complete; commits: `4d94829` (duplicate-field merge with evidence union + strict document-level `missing_required_fields` review gate), `16e856b` (explicit 40M-pixel direct-image decode cap), `39ec978` (deterministic per-field/amount validation with decimal-safe AR/US parsing and coherence checks), `8d660cc` (versioned persistence, human corrections, audit event, canonical validation/manifest hashes, and verification endpoints). Verification: full disposable-PostgreSQL suite 117 passed; Ruff check/format clean; Alembic upgrade to head `c3b7f1a2d4e5` and `alembic check` clean. Native review assessment over `1190b83..8d660cc` returned `risk: medium` (`executable_change` on the additive migration), `under_budget`, `review_due=false`, so no review was started. No push or PR.
- T5b — Derived monetary suggestions and confirmed-source corrections; linked S5/S6; route: inline (sequential, single writer); status: complete; commits: `11f736f` (advisory deterministic suggestions nested in `missing_fields`, `derived_accepted` source, migration `e1a7c3f9d2b4`, Postman/docs), review-driven follow-up `030f75f` (corrections preserve document-level review reasons so a partial-page or no-candidate run cannot become `completed`); verification: full disposable-PostgreSQL suite 125 passed, Ruff check/format clean, Alembic upgrade to head `e1a7c3f9d2b4` and `alembic check` clean.
- T6 — Minimal browser workflow for upload, processing status, and field review/correction; bounded evaluation dataset and end-to-end checks; linked S1/S2/S5/S8; route: inline (sequential); status: completed; merged in `2afaddc`; follow-up evaluator compatibility fix and report on `fix/t6-evaluator-local-cookie`; evaluation report: `evaluation/reports/t6-evaluation-2026-12-08.json`.

Initial authored-change forecast: approximately 900 lines across the vertical flow; planning estimate only, not a cap or reason to omit necessary tests. T1 measured 2,067 authored changes including tests and migration (2,064 additions, 3 deletions); T3 measured 1,831 authored changes including its test-only fixture follow-up (1,810 additions, 21 deletions, generated fixture excluded); T2 and T4-T6 remain unestimated.

## Log
- L1 — User request, verbatim:
  > "Apruebo utilizar qwen3.5:4b mediante Ollama para el primer incremento, sujeto a evaluación y con posibilidad de reemplazarlo si los resultados no cumplen los criterios definidos.
  >
  > Condiciones:
  >
  > - Mantener el proveedor LLM desacoplado de la lógica de dominio.
  > - Utilizar salidas estructuradas y validación de esquema mediante Pydantic.
  > - El LLM propone valores; las validaciones deterministas controlan su aceptación.
  > - Cada campo debe conservar evidencia verificable. El modelo no puede inventar páginas, coordenadas ni fragmentos de origen.
  > - Los resultados sin evidencia suficiente, ambiguos o inválidos deben derivarse a revisión humana.
  > - Evaluar exactitud por campo, validez estructural, latencia y consumo de recursos utilizando nuestro dataset.
  > - No considerar el modelo validado para producción por el solo hecho de completar el flujo.
  >
  > Podés avanzar con la preparación del repositorio Git y la implementación incremental del primer flujo vertical.
  >
  > Mantené el alcance y los criterios de aceptación separados. Seguí ODD: evitá documentación por rutina, no agregues complejidad anticipada y verificá cada incremento con pruebas reales.
  >
  > Si durante la implementación aparece una decisión arquitectónica o de producto de impacto, detenete y consultame."
- L2 — Repository initialized on `main`; feature branch `feature/idpp-first-vertical` created. No source files or dependencies exist yet.
- L3 — T0 completed in `393727b`. PostgreSQL became healthy through Compose; a temporary Python 3.12 test environment was prepared. The first pytest RED was the expected missing `idpp.app` module before implementation.
- L4 — T1 implementation passed 22 PostgreSQL-backed tests; Ruff check/format and Alembic upgrade/check passed. An independent verifier marked S2 met and T3-T8 pending, and reported malformed Argon2 hashes plus non-ASCII CSRF/NUL username inputs as advisories; those input cases were corrected and covered by tests.
- L5 — User selected “Cadena sobre rama de funcionalidad” (“Las PRs posteriores se basarían en la anterior; mantiene diffs enfocados y deja una rama integradora para el cierre.”). This sets `feature-branch-chain`; it does not authorize publishing or opening a PR.
- L6 — T1 completed in `63d68aa`. `gentle-ai review mode status` returned `off (decided by global)`, so no RDD review was started. This closes only the auth/RBAC increment; T2-T6 remain pending.
- L7 — User request, verbatim:
  > "Apruebo utilizar almacenamiento local para T2, sin incorporar MinIO por ahora.
  >
  > Condiciones:
  >
  > - Los originales deben almacenarse fuera del directorio público de la aplicación.
  > - Calcular SHA-256 sobre los bytes exactos recibidos.
  > - Persistir en PostgreSQL la referencia al objeto, nombre original, tamaño, MIME type y hash.
  > - Utilizar identificadores internos únicos para los archivos, sin confiar en nombres o rutas proporcionados por el usuario.
  > - Validar tamaño, extensión y contenido real del archivo.
  > - Evitar sobrescrituras accidentales.
  > - Mantener la posibilidad de incorporar almacenamiento S3-compatible en el futuro sin acoplar el dominio al filesystem local.
  >
  > No incorporar MinIO, S3 ni infraestructura adicional en esta etapa.
  >
  > Podés avanzar con T2 incrementalmente, incluyendo pruebas de integridad, manejo de errores y persistencia.
  >
  > Mantené el alcance y los criterios de aceptación separados. No consideres T2 terminado hasta verificar el comportamiento real contra PostgreSQL y el almacenamiento local."
- L8 — User approved the proposed 25 MiB configurable maximum: "si me parece bien".
- L9 — T2 verification completed against PostgreSQL and local filesystem: full suite 31 passed; Ruff check and format check passed; Alembic upgrade and check passed. Independent verification found no T2 blockers. The `/documents` body limit returns 413 above the configured cap without imposing that cap on unrelated routes (`/auth/login` retains its 422 validation response). Known scoped limitations: T2 uses signature sniffing rather than full PDF/image decoding (T3); abrupt process termination can leave an orphaned object. Completed in commits `a803ee7` and `c2f2dae`.
- L10 — User request and approved design, verbatim:
  > "Apruebo persistir el texto extraído y los fragmentos de evidencia en PostgreSQL, vinculados a cada processing_run y protegidos por el mecanismo de integridad de esa ejecución.
  >
  > Para este MVP, priorizaría trazabilidad y consistencia sobre evitar una duplicación controlada. El texto extraído es un resultado del procesamiento, no un reemplazo del documento original.
  > Condiciones de diseño
  > 1. Vinculación por ejecución: cada página y fragmento debe pertenecer a un processing_run. Un reprocesamiento genera nuevos registros, sin sobrescribir los anteriores.
  > 2. Trazabilidad por página: conservar número de página, texto extraído, método utilizado (pdf_text u ocr), motor y versión cuando corresponda.
  > 3. Evidencia: guardar referencias a página, coordenadas normalizadas, texto fuente y tipo de extracción. No inventar coordenadas para extracción directa de PDF si no están disponibles.
  > 4. Integridad: incluir páginas y fragmentos en el snapshot canónico y su hash, según las reglas ya definidas.
  > 5. Datos sensibles: no registrar texto completo en logs, errores ni mensajes de diagnóstico. El acceso debe quedar sujeto a la autorización existente.
  > 6. Retención: no incorporar borrado automático ni políticas de retención sin una decisión explícita posterior.
  > Alcance funcional
  > - Persistir el texto extraído por página y los fragmentos de evidencia en PostgreSQL.
  > - Mantener la relación con documento, ejecución y campos extraídos.
  > - Permitir que T4 consulte la evidencia sin volver a procesar el archivo original.
  > Criterios de aceptación
  > - El texto de cada página puede recuperarse asociado a su ejecución.
  > - Las evidencias apuntan a páginas y regiones correctas cuando existen coordenadas.
  > - Los reprocesamientos conservan las versiones anteriores.
  > - El hash permite detectar alteraciones en el contenido persistido.
  > - No se filtra texto sensible en logs.
  > - Las pruebas cubren PDFs con texto, PDFs escaneados e imágenes.
  > Podés avanzar con ese enfoque en T3. No agregaría cifrado a nivel de campo, almacenamiento externo ni mecanismos de inmutabilidad en este incremento; los revisaremos si aparece una necesidad concreta."
- L11 — User approved the proposed T3 library architecture with "si podemos hacer eso": pypdf for native PDF text, pypdfium2 for rendering scanned PDF pages, and Tesseract 5.5.5 for OCR. This approval does not include installing missing software; the current environment has no pypdf, pypdfium2, or Tesseract installation.
- L12 — T3 implementation and verification: installed pypdf 6.21.4, pypdfium2 5.15.2, Pillow 12.3.0, and Tesseract 5.5.5 with `spa` and `eng` in the local environment after user authorization. The full PostgreSQL-backed suite passed 44 tests before the final unreadable-image correction; the focused regression test passed after it. Ruff check/format and Alembic upgrade/check passed. Independent verification found one S3 blocker: a signature-valid corrupt image returned 503 and rolled back instead of becoming reviewable. The implementation now validates image bytes and persists an empty OCR page with `needs_review`; the new focused regression is green. Remaining non-blocking verifier advisories: mixed PDFs with a blank OCR page remain at document status `processing` when another page has usable text; an unrenderable scanned page is recorded as empty `pdf_text`; a pypdf parse error does not attempt PDFium/OCR fallback. No full-suite rerun was performed after the bounded correction. No commit yet.
- L13 — T3 closed in work-unit commit `60e7ca0` (`feat(extraction): persist per-run invoice evidence`). The corrupt-image regression passed after the single bounded correction. The full suite was not rerun after that correction; no push or PR was performed.
- L14 — User requested final regression closure without functional changes. The first full run at `a87c624` exposed three unit tests whose fake OCR byte strings were not decodable by the new image validator; production behavior was unaffected. Updated those test doubles to use a valid in-memory PNG and committed only that test fix as `6ff4d6b`. Final full PostgreSQL suite: 45 passed; Ruff check/format and disposable-PostgreSQL Alembic upgrade/check passed. Corrupt image → `needs_review`; OCR/Tesseract runtime errors → rollback with no persisted run or stored file; successful T3 extraction remains `processing` intentionally pending T4. Advisory treatment: (1) a mixed PDF with an empty OCR page remains processing while T4 is pending; T4 must settle incomplete evidence into a terminal outcome. (2) an unrenderable page is needs_review, but the page method/engine does not distinguish render failure; retain as a traceability limitation for a future scoped change. (3) pypdf parse errors produce needs_review without a PDFium fallback or persisted error reason; safe non-success behavior is acceptable as a documented T3 limitation unless a realistic recoverable PDF demonstrates a need to change it. No push or PR.
- L15 — User verification and T4 direction, verbatim:
  > "T3 está implementado y funcionalmente verificado en buena parte, pero todavía no lo consideraría completamente cerrado desde el punto de vista de regresión. La causa es concreta: las 44 pruebas pasaron antes del último arreglo y solo se ejecutó la regresión específica después.
  >
  > Mi recomendación es cerrar esa brecha de verificación antes de comenzar T4. No hace falta reabrir el diseño ni modificar el alcance de T3.
  > Evaluación de los resultados
  > Aspecto	Evaluación
  > Extracción nativa PDF	Implementada
  > OCR con Tesseract 5.5.5	Implementado
  > Evidencia por página	Implementada
  > Persistencia versionada	Implementada
  > Verificación de hash	Implementada
  > Imágenes corruptas	Corregidas; regresión específica aprobada
  > Suite PostgreSQL completa	Pendiente de repetición
  > Ruff y Alembic	Aprobados
  >
  > Los tres avisos pendientes
  > No los trataría automáticamente como bloqueantes, pero sí definiría su tratamiento:
  > 1. PDF mixto que permanece en processing: es el más importante. Un documento no debería quedar indefinidamente en ese estado. T4 necesita estados terminales y resultados recuperables.
  > 2. Página no renderizada registrada como pdf_text vacío: conviene preservar la distinción entre extracción sin texto y fallo de renderizado. De lo contrario, se pierde información sobre qué ocurrió.
  > 3. Error de lectura de pypdf sin fallback OCR: puede ser una limitación aceptable para este incremento si el error queda registrado y el documento pasa a revisión, sin aparentar un procesamiento exitoso.
  > Próximo paso: cierre de T3
  > Le pediría a OpenCode una verificación focalizada, sin introducir cambios funcionales adicionales:
  > - Ejecutar nuevamente la suite PostgreSQL completa después de a87c624.
  > - Confirmar Ruff y Alembic sobre el estado final.
  > - Verificar que el arreglo de imágenes corruptas no haya afectado otros formatos.
  > - Confirmar que no queden documentos en estados no terminales por errores de procesamiento.
  > - Informar el resultado de cada uno de los tres avisos y si requiere corrección o puede quedar registrado como limitación.
  > T4: siguiente incremento
  > Una vez cerrada esa verificación, T4 debería concentrarse en la clasificación y extracción estructurada de campos con el LLM, utilizando la evidencia persistida por T3.
  >
  > El riesgo que identificaste —el nuevo formato persistido de páginas y evidencias— merece atención: T4 debe consumir ese contrato, no duplicar la extracción ni acoplarse a detalles internos de Tesseract o pypdf.
  >
  > Mi decisión: mantener los commits 60e7ca0 y a87c624, no hacer push ni abrir PR todavía y completar la verificación pendiente antes de avanzar. No modificaría la arquitectura por los avisos actuales."
- L16 — User confirmed the T3 advisories remain documented and assigned the mixed-PDF partial-page policy to T4, verbatim:
  > "Mantendría documentados estos dos puntos para no ampliar innecesariamente T3:
  > - Fallo de renderizado: los metadatos no distinguen explícitamente ese fallo.
  > - Error de pypdf: deriva a needs_review, pero no registra un motivo específico ni intenta fallback OCR.
  > El PDF mixto con una página OCR vacía sí merece atención en T4: hay que determinar cómo consumir resultados parciales sin confundir una página sin texto con una extracción completa y confiable."
- L17 — User request, verbatim: "podemos continuar con T4". Started T4 on `feature/idpp-first-vertical-t4`, based on merged T3 commit `79f1ca6`.
- L18 — T4 implementation and tests are in progress. The final focused PostgreSQL-backed checks passed (32 tests), and the full disposable-PostgreSQL suite passed (54 tests); Ruff check/format and `git diff --check` passed. Two synthetic local Ollama inference attempts returned `The structured extraction provider is unavailable.` with 120-second and 300-second limits, although `/api/tags` listed `qwen3.5:4b`; real inference remains unverified, and no further model retry is planned.
- L19 — Independent verification identified two provider-boundary failure paths: environment proxy settings could route the local request through a proxy, and truncated HTTP responses could escape sanitization. T4 now disables proxy auto-detection, sanitizes `HTTPException`, records provider/model and safe reason metadata, and routes empty/unusable outputs to review. Structured invoice type candidates are limited to A/B/C/E/T. The focused PostgreSQL-backed suite passed 27 tests after these corrections; the full post-correction suite remains pending.
- L20 — After final formatting, the focused PostgreSQL-backed checks passed (36 tests), the full disposable-PostgreSQL suite passed (58 tests), and Ruff check/format plus `git diff --check` passed.
- L21 — The bounded verifier recheck confirmed proxy auto-detection is disabled and truncated HTTP responses are sanitized. One advisory remains: an invalid object returned by a future non-Ollama provider uses the default `provider_unavailable` reason instead of `invalid_provider_output`; the current Ollama adapter validates its own response. Real Ollama inference remains unverified.
- L22 — User request, verbatim: "revisar el riesgo detectado e implementar un plan para solucionar o mitigar". Native review acknowledged the T4 candidate as approved and classified redirect finding `R3-001` as refuted; the user nevertheless authorized a separate defense-in-depth follow-up to reject every HTTP redirect and prevent off-host forwarding.
- L23 — Implemented the user-authorized redirect hardening with a redirect-rejecting urllib handler and regression tests for 301/302/303/307/308. RED was observed before the handler change; the focused provider tests passed (12), the full disposable-PostgreSQL suite passed (60), and Ruff check/format passed. No off-host wire request was made.
- L24 — After adding coverage for all redirect statuses and sanitized redirect errors, the focused provider suite passed (21 tests), the full disposable-PostgreSQL suite passed (69 tests), and Ruff check/format plus `git diff --check` passed. No external-host request was made.
- L25 — Independent redirect verification passed for all five HTTP redirect status codes with an offline loopback fixture; collector received no requests, and normal 200 responses still worked. Python 3.12's baseline handler already refused 307/308 POST redirects but followed 301/302/303 as GET; the mitigation rejects all redirects. Live Ollama remains unverified.
- L26 — Redirect-hardening commit `5259221` received a high-risk item 2 assessment and native review lineage `review-4603e4ae9ca2a535`; the exact acknowledgement succeeded and burned authority. Review reported no blocker; advisories remain for the absence of a committed opener-level redirect-wire test. The follow-up is closed, but T4 remains in progress pending real Ollama inference and its later field-persistence/validation phases.
- L27 — User confirmed Ollama runs on this machine. The first synthetic extraction call returned sanitized `invalid_provider_output`; the prompt now requires `invoice_type` to be one uppercase A/B/C/E/T letter or omit it. `/api/tags` and `/api/ps` list the model; a minimal JSON-schema `/api/chat` request returned HTTP 200 and valid JSON. The full Pydantic schema with empty evidence timed out at 60 seconds. After switching to JSON mode, one short synthetic extraction call returned sanitized `provider_unavailable` at 120 seconds; a bounded diagnostic at 60 seconds identified `TimeoutError`. No raw request or model output was retained. Focused/full suites pass (21/69), but real end-to-end inference remains unverified.
- L28 — Root cause identified from the local Ollama server log: `qwen3.5:4b` is a thinking model and, without `think: false`, spent the whole generation budget on chain-of-thought (even a 4-token prompt ran the full 60s), so the client timed out before any final JSON. The `/v1/completions` runner returned 200 while `/api/chat` logged 500 at the client's timeout, confirming a generation-bound stall, not a transport or schema failure. Fix: send `think: false`, bound generation with `options.num_predict: 2048`, and restore the schema-constrained `format` (`InvoiceExtractionResponse.model_json_schema()`) now that thinking is off; Pydantic still validates the result. Also fixed the defensive `TypeError`/`ValidationError` path to report `invalid_provider_output` instead of `provider_unavailable`, with a new regression test. Real local end-to-end inference through `extract_invoice` now returns `completed` for the synthetic invoice: `invoice_type=A`, `total=$121000,00`, evidence refs `p1:page`/`p1:e0`; taxes were not extracted, which is model accuracy and belongs to T6/S8. Focused suite 22 passed, full suite 70 passed, Ruff check/format and `git diff --check` clean. Committed as `ad3d63c`; T4 marked complete; no push or PR.
- L29 — Security review triage verified against the code. Verdict: none of the five points blocks T5. Tenant isolation is explicitly out of scope (`README.md:220`; S1) and no document read/list endpoint exists yet. File size is capped while streaming (`storage.py:97-100`), the route caps the body (`app.py:181`), PDF render is capped at 12M pixels (`extraction.py:16-17`, `257-260`), and direct images use Pillow's decompression-bomb guard (`extraction.py:369-389`). Tesseract uses `subprocess.run` with a list and no shell, and `language` is server config (`extraction.py:310-316`). Audit details are metadata-only (`documents.py:95-121`) and user snapshots exclude password/token (`users.py:34-39`). No login rate limiting exists. User decision: defer everything; record only the explicit image pixel cap as a T5 advisory; rate limiting remains a pre-external-exposure task.
- L30 — User request, verbatim: "si hagamos que este branch sea el inicio de T5". The `feature/invoice-extraction-hardening` branch (commit `4d94829`) was renamed to `feature/idpp-first-vertical-t5` and adopted as the first T5 slice. It merges duplicate same-value field proposals (unioning evidence, capped at 16) while still rejecting conflicting values, adds `REQUIRED_INVOICE_FIELDS` (issuer_name, issuer_tax_id, issue_date, subtotal, tax_total, total), and returns `needs_review`/`missing_required_fields` when any is absent. The user decided the required set stays strict. Verification: focused and full disposable-PostgreSQL suites (79 passed), Ruff check/format clean; live `qwen3.5:4b` run on the synthetic invoice merged the duplicate `tax_total`, preserved 7 fields, and correctly reported `missing_required_fields` because the model does not extract issuer_name/issuer_tax_id. Remaining T5 scope: per-field states, decimal-safe amount validation, versioned corrections, audit events, canonical hashes, and verification. No push or PR.
- L31 — T5 completed. Added deterministic per-field validation (`invoice_validation.py`) with `accepted`/`needs_review`/`not_found` states, decimal-safe AR/US amount parsing, and strict `subtotal + tax_total == total` plus tax-sum coherence; persisted `extracted_fields`/`extracted_taxes`/`validation_results` through an additive migration `c3b7f1a2d4e5` (the `processing_runs` hash/parent columns already existed from `a47c9ebefda8`); human corrections create a linked `human_correction` run that preserves the parent extraction and writes an `invoice_field_corrected` audit event in the same `get_db` transaction; versioned canonical SHA-256 validation and manifest digests are exposed through `POST /processing-runs/{id}/corrections` and `GET /processing-runs/{id}/verification`; direct image decoding is capped at 40M pixels. Verification: full disposable-PostgreSQL suite 117 passed, Ruff check/format clean, Alembic upgrade to head and `alembic check` clean. Native risk assessment over `1190b83..8d660cc`: `risk: medium`, `review_due_reason: under_budget`, `review_due: false`; no review started. Committed as `16e856b`, `39ec978`, `8d660cc`; no push or PR. The Postman collection export remains untracked.
- L32 — User request and approved design, verbatim: "explica un poco más que serían las sugerencias derivadas" … "si diseñalo así, así queda más modular". Implemented advisory, deterministic suggestions for missing monetary fields. `derive_field_suggestions` reads only accepted tax breakdowns and the arithmetic identity already validated by T5: `subtotal` from `tax_breakdown_taxable_base_sum`, `tax_total` from `tax_breakdown_amount_sum`, and `total` from `subtotal_plus_tax_total`; each suggestion carries `basis`, `based_on`, and the inherited `evidence_refs`, is nested under the corresponding `missing_fields` entry, never changes the run outcome, and is not persisted until confirmed. Confirmation reuses the corrections endpoint with an optional `source` (`human` default, `derived_accepted`), persisted on the corrected field and recorded in the audit event; migration `e1a7c3f9d2b4` extends `ck_extracted_fields_source`. Suggestion for `subtotal`/`tax_total`/`total` is withheld unless every tax line is accepted and carries the needed amount/base. The scanned-invoice run `330de989` reproduced zero header extraction twice with `qwen3.5:4b`; the OCR text was complete, so the cause is model quality (T6/S8), not OCR or T5. Verification: full disposable-PostgreSQL suite 123 passed, Ruff check/format clean, Alembic upgrade to head and `alembic check` clean; Postman collection updated with `correction_source`. No push or PR.
- L33 — T5b committed as `11f736f`. RDD enabled; native review `review-89cb3b4f32586989` over the pending `1190b83..HEAD` slice returned `high_risk` (Postman collection scripts flagged as a process signal), the user consented, and three lenses (risk/readability/reliability) were captured and approved; authority burned via exact `review.acknowledged/v1`. All findings were WARNING/SUGGESTION and none blocked. Native admission rejected finding locations whose paths contain spaces (the frozen candidate includes `postman/collections/IDPP API/...`), so those claims were preserved as lens evidence. Reliability finding confirmed against code and README:153: `apply_human_correction` forced `partial=False` and dropped the parent's document-level reason, so correcting one field on a partial-page or no-candidate run could produce `completed`. Fixed with `CORRECTION_PRESERVED_REASONS` and two parametrized regression tests; RED observed before the fix. Full PostgreSQL suite 125 passed, Ruff check/format clean, `git diff --check` clean. Committed as `030f75f`; native assessment of this follow-up returned `medium`/`under_budget`, `review_due=false`, so no new review was started. No push or PR.
- L34 — User requested continuing T6. Added the public minimal browser shell with login, upload, synchronous status loading, validation-state rendering, and CSRF-protected human corrections; added authenticated `GET /processing-runs/{run_id}` without introducing background processing. Added `evaluation/invoice_dataset.json` covering one native-text PDF and two OCR inputs plus `scripts/evaluate_invoice_dataset.py`, which reports per-field accuracy, schema validity, latency, and evaluator RSS with explicit limitations. Browser/API workflow tests pass (2); full disposable-PostgreSQL suite passes (127); Ruff check/format and `git diff --check` pass. The live evaluator and real browser execution remain pending because no evaluation server/browser runner was launched in this slice.
- L35 — User requested a correction confirmation step and deterministic future-date validation. The browser now shows entered values before persistence with Edit/Confirm actions; confirmed values use one batch endpoint and one linked correction run instead of sibling runs. `issue_date` values recognized as `DD/MM/YYYY` or `YYYY-MM-DD` dates in the future become `needs_review` with `future_issue_date`. Added regression coverage for batch versioning and future dates. Focused checks pass (43), full PostgreSQL suite passes (129), Ruff check/format and `git diff --check` pass. Live browser/evaluator verification remains pending.
- L36 — User continued T6 and ran the bounded evaluator against the local API using the reviewer configuration from `.env` (the configured username was corrected at invocation from `postman-reviewer` to the existing local `postman_reviewer`; no secrets were exposed). The evaluator initially exposed an HTTPX/local HTTP incompatibility: Secure cookies were withheld from `http://localhost`, causing a false 403; the evaluator now mirrors localhost browser behavior by explicitly forwarding its local cookie jar only for loopback HTTP. Three cases executed: native-text PDF accuracy 0.7778 (7/9), scanned PDF 0.0 (0/7), scanned image 0.0 (0/7); all three responses were schema-valid and `needs_review`; average latency 9500.72 ms; evaluator RSS 29,328 KB baseline / 33,568 KB max. The report is saved at `evaluation/reports/t6-evaluation-2026-12-08.json`. Findings do not establish production readiness; OCR cases require model/OCR investigation.
- L37 — User authorized trying a deterministic fallback for OCR. Tesseract text was complete, so the fallback fills only absent fields with unambiguous labels from OCR page text, preserves page-level evidence references, adds explicit IVA breakdowns, and never overrides provider proposals or resolves conflicting labels. Focused extraction tests: 27 passed; full PostgreSQL suite: 130 passed; Ruff and formatting checks passed. Live evaluator improved OCR cases from 0/7 to 7/7 each: both OCR cases completed; native PDF remained 7/9 and needs review. Overall bounded accuracy is 0.9259, schema validity 3/3, average latency 7686.92 ms, evaluator RSS 29,296 KB baseline / 33,536 KB max. Report: `evaluation/reports/t6-ocr-fallback-2026-12-08.json`. This is a bounded fallback, not a production-accuracy claim.
- L38 — User approved extending the deterministic labeled fallback to native text. The fallback now fills absent fields and labeled taxes from any extracted page text, while preserving provider values and evidence-bound citations. Added native-text regression coverage and updated the browser workflow expectation. Full disposable-PostgreSQL suite: 131 passed; Ruff, formatting, and diff checks clean. Live bounded evaluator: all 3 cases schema-valid and completed; native PDF 9/9, scanned PDF 7/7, scanned image 7/7; average field accuracy 1.0, average latency 9271.66 ms, evaluator RSS 29,328 KB baseline / 33,376 KB maximum. Report: `evaluation/reports/t6-native-fallback-2026-12-08.json`. The account and three evaluation documents were disposable and removed after the run. Results remain non-production evidence.
