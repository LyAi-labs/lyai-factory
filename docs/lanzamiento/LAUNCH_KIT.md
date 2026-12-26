# Kit de Lanzamiento · LyAi Factory (`Planta 3D`)

> **Estado de publicación real:**
> - **GitHub público:** `https://github.com/LyAi-labs/lyai-factory` (Release `v1.0.0`).
> - **YouTube / TikTok / Instagram:** guiones, carrusel y plantillas de respuesta listos para publicación.

---

## 1. GitHub Release (`v1.0.0`)

- **About description:** `Spec-driven, human-gated software factory for AI coding agents — with an interactive 25-node 3D floor (Three.js + React + VS Code).`
- **Topics:** `ai-agents`, `software-factory`, `threejs`, `vscode-extension`, `spec-driven-development`, `developer-tools`
- **Social Preview:** subir `docs/lanzamiento/social-preview-1280x640.png` (`1280×640`).
- **Demo GIF en `README.md`:** `docs/lanzamiento/demo-planta3d.gif`.
- **Notas de Release:**
  - **Highlights:** Planta 3D interactiva (25 nodos PBR en Three.js `0.187.0`), submenús flotantes bajo demanda (`KPIs`, `Filtros`, `Terminal`, `Juntas`), code-splitting (`vendor-three` / `vendor-ui`) y extensión de VS Code `lyai.factoria v1.4.0`.
  - **Verification:** `tsc --noEmit` (0 errores), `69/69` tests de panel, `7/7` tests de extensión VS Code, Playwright `PAGE_ERRORS=0`.
  - **Governance:** flujo `spec → worktree → verificador → revisores → OK humano`. Sin atajos a `main`.

---

## 2. YouTube (`16:9`, 5–8 min)

- **Opciones de título SEO:**
  1. `Construimos una Factoría de Software IA en 3D (25 nodos, Three.js y VS Code)`
  2. `Cómo orquestar agentes IA sin perder el control humano · LyAi Factory 3D`
- **Descripción (primera línea = enlace repo):**
  ```text
  Código y documentación: https://github.com/LyAi-labs/lyai-factory

  Recorrido técnico real por LyAi Factory: una planta 3D interactiva en Three.js que conecta 25 nodos reales de desarrollo (ingesta, diseño, builder, verificador, revisores y control humano) con su panel web y la extensión de VS Code (v1.4.0).

  Capítulos:
  00:00 El problema: agentes IA sin control ni visibilidad
  00:35 Planta 3D a pantalla completa (25 máquinas PBR)
  01:55 Menús flotantes bajo demanda: KPIs, Filtros y Terminal real
  03:15 Close-up del núcleo Brain y vitrinas hot-swap
  04:30 Optimización de carga (code-splitting + texturas 2K)
  05:20 Extensión de VS Code sincronizada (lyai.factoria v1.4.0)
  06:10 Cómo probarlo y contribuir en GitHub
  ```
- **Comentario fijado:** `Si quieres ver una parte concreta de la arquitectura (verificador, worktrees, extensión VS Code o motor Three.js), dime abajo y grabo el desglose técnico. Repo: https://github.com/LyAi-labs/lyai-factory`

---

## 3. Guiones verticales (`9:16` · `1080×1920` · caja segura `900×979 px`)

Válidos para **YouTube Shorts**, **TikTok** e **Instagram Reels** sin que la UI tape subtítulos ni CTAs.

### Clip 1 — Hook visual («De caos a factoría 3D», 28 s)
- `0–3s`: Toma real de `full-cerrado.png` entrando en pantalla. Texto: *«Así se ve una factoría de agentes IA cuando dejas de leer logs.»*
- `3–14s`: Zoom al núcleo `Brain` (`despues-closeup-brain.png`). Voz: *«Cada una de estas 25 máquinas es un nodo real: entrada, spec, builder, verificador, seguridad y tu OK humano.»*
- `14–23s`: Abrir submenú `KPIs` y `Terminal` (`full-kpis.png` → `full-terminal.png`). *«La planta ocupa el 100% de la pantalla; la telemetría solo sale cuando la pides.»*
- `23–28s`: CTA limpio en centro: `github.com/LyAi-labs/lyai-factory`

### Clip 2 — Rendimiento real («Por qué no bloquea el navegador», 30 s)
- `0–4s`: *«Pasar una escena 3D de 1.5 MB a carga rápida sin perder detalle.»*
- `4–18s`: Mostrar split `vendor-three` (`606 kB`) / `index` (`748 kB`), pantallas `1024×640` en GPU y `512×320` en software GL.
- `18–30s`: Resultado: `69/69` tests en verde, `PAGE_ERRORS=0`. CTA: *«Repo en bio.»*

### Clip 3 — Sincronía VS Code + Web (25 s)
- `0–4s`: *«La misma planta 3D dentro de VS Code.»*
- `4–18s`: Explicar proxy `neuralGraphProvider.ts` → `lyai.factoria v1.4.0` sin versiones solapadas.
- `18–25s`: *«Todo controlado desde un solo sitio. Link en bio.»*

---

## 4. Instagram Carrusel (`4:5`, `1080×1350`)

- Ficheros listos en `docs/lanzamiento/carrusel-instagram/slide-1.png` .. `slide-5.png`.
- **Caption:**
  > Unimos 25 nodos reales de desarrollo con agentes IA en una planta 3D interactiva (Three.js + React + extensión VS Code v1.4.0).
  >
  > La vista 3D ocupa toda la pantalla; KPIs, filtros y terminal en vivo aparecen solo bajo demanda. Todo bajo control humano antes de tocar `main`.
  >
  > Código y seguimiento en `github.com/LyAi-labs/lyai-factory` (enlace en bio).
  >
  > #opensource #threejs #aiagents #vscode #devtools #softwareengineering

---

## 5. Plantillas de respuesta (GitHub / YouTube / TikTok / Instagram)

- **Pregunta de instalación / requisitos:** `Necesitas Node.js 20+, Python 3.10+ y git. El arranque rápido y la guía de la extensión VS Code están en el README del repo: https://github.com/LyAi-labs/lyai-factory`
- **Pregunta sobre si sustituye a un desarrollador:** `No: está diseñada al revés (human-gated). Los agentes proponen, verifican y auditan en worktrees aislados; nada pasa a main sin revisión y aprobación humana.`
- **Reporte de bug en Issue:** `Gracias por el reporte. Para reproducirlo rápido indícanos: SO, versión de Node/VS Code, vista afectada (Planta 3D / Tablero / Extensión) y el error de consola si existe.`
- **Propuesta de PR / contribución:** `Buena idea. Revisa CONTRIBUTING.md para el flujo local (tsc --noEmit + npm test). Si abre cambios de UI, adjunta captura en escritorio y móvil.`
