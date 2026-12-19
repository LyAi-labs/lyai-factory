# Componentes Canónicos y Catálogo `lyai-shared` (`SD-COMP-*`)

Define las especificaciones cuantitativas y medibles con Playwright para los componentes estructurales del Moodboard (`00_PRIMARY_VISUAL_TARGET.png`) y de las 6 referencias de handoff (`01..05`), así como la política de reutilización de `$FACTORY_APP_ROOT/lyai-shared/registry.json`.

---

## `SD-COMP-01` · Tarjeta con Foto (`PhotoCard` · Servicios y LBL)

Presente en `03_MOUNTAIN_SERVICES_PANEL.png`, `04_LBL_PANEL.png` y `01_LBL_FUNCTIONAL_REFERENCE.png` en dos variantes:

1. **Variante Portada / Destacado (`HeroOfferCard`)**:
   - Fotografía real de borde a borde superior o fondo con gradiente inferior oscuro (`linear-gradient(180deg, rgba(8,21,33,0) 35%, rgba(8,21,33,0.88) 100%)`).
   -Altura total `180px – 260px` en móvil, radio exterior `16px – 24px`.
   - Píldora de categoría en esquina o sobre el título (`OFERTA`, `MÚSICA`, `GASTRONOMÍA`, `ALOJAMIENTO`) con altura `>= 22px`, texto `>= 11px` bold en mayúsculas.
   - Título (`16px – 20px`, blanco `#FFFFFF`), subtítulo de vigencia/horario (`Happy Hour · 17:00 - 18:00`) y flecha o CTA de acceso.
2. **Variante Lista Compacta («Cerca de ti» / «Actividades»)**:
   - Miniatura fotográfica cuadrada o `4:3` a la izquierda (`64×64px` a `88×88px`, radio `12px`, `object-fit: cover`).
   - Bloque central con título (`15px – 17px`, peso `600–700`), categoría + distancia (`Restaurante · 300 m`) y línea de estado/precio en color semántico (`Abierto · 12:00 - 22:00` o `Desde 45 €`).
   - Indicador derecho (valoración `★ 4.8` o chevron `>`).

- **Regla dura**: Ninguna tarjeta de aceptación puede mostrar una imagen rota (`img.complete && img.naturalWidth > 0`) ni un rectángulo vacío de placeholder cuando existe el recurso real.
- **Cómo lo mide Playwright (`SD-COMP-01`)**:
  ```js
  // Comprueba que todas las imágenes visibles (<img>, <svg>, <canvas>) en tarjetas están cargadas
  // (naturalWidth > 0 para <img>) y tienen dimensiones >= 24x24 px.
  ```

---

## `SD-COMP-02` · Hub Espacial (`SpatialHub` · Control Central y Selector de Herramientas)

Definido en `05_SPATIAL_NAVIGATION_PANEL.png`:

1. **Estado compacto (uso habitual)**:
   - Botón central flotante o integrado en la barra inferior con el isotipo de LyAi sobre fondo oscuro `#0A1622` y anillo turquesa `#00A8B5`.
   - Dimensiones mínimas: **`>= 48×48 px`** (óptimo `56×56 px` a `64×64 px`), radio `50%`.
   - Ocupación máxima en estado compacto: **`<= 12 %`** del área del viewport para no tapar el mapa ni el contenido.
2. **Estado expandido (selector radial / modal)**:
   - Muestra los 3 satélites de herramientas alrededor del centro: **Rutas** (`Route Studio`), **Servicios** (`Mountain Services`) y **LBL** (`Live Business Ledger`), cada uno con icono + etiqueta visible y área táctil **`>= 48×48 px`**.
   - Incluye acceso explícito a **Voz** (asistente con estados de escucha, procesamiento y cancelación) y controles visibles equivalentes a los gestos (`Toca · Volver al Hub`, `Mantén · Selector`, `Desliza · Cambiar de entorno`).

- **Cómo lo mide Playwright (`SD-COMP-02`)**:
  Verifica que el control de navegación principal o Hub tenga área táctil `>= 48×48 px` y no supere el `15 %` del alto del viewport en su estado compacto.

---

## `SD-COMP-03` · Panel Superpuesto / Bottom Sheet (`OverlaySheet` · Route Studio y Filtros)

Definido en `02_ROUTE_STUDIO_PANEL.png` (`RS-01`, `RS-02`, `RS-03`) y `01_LBL_FUNCTIONAL_REFERENCE.png`:

- **Sobre mapa activo (`RS-01`)**:
  - El panel inferior de resumen (`Ruta alpina · 12.4 km · +620 m` + minigráfico de perfil + CTA `Iniciar ruta`) se superpone en la parte inferior con fondo oscuro `#0E2233` (`rgba(14, 34, 51, 0.94)`), radio superior `20px – 24px`, dejando **al menos el 55 % superior del viewport libre** para gestos táctiles sobre el mapa real (`sheetRect.height <= viewport.height * 0.45`).
- **En planificador o detalle (`RS-02`, `RS-03`)**:
  - Agrupa selectores de punto (`Desde`, `Hasta`, `Paradas`), píldoras de perfil (`Rápida`, `Equilibrada`, `Técnica`), curva altimétrica en cian `#00A8B5` y CTA primario fijo en la base (`Ver detalles` / `Guardar ruta`).

- **Cómo lo mide Playwright (`SD-COMP-03`)**:
  En pantallas con lienzo cartográfico (`canvas` / `[data-map]` / `.maplibregl-map`), verifica que el área visible del mapa o contenedor principal sea `>= 45 %` del viewport o que el panel superpuesto no bloquee la totalidad del lienzo.

---

## `SD-COMP-04` · Botón con Área Táctil para Guantes (`GloveButton · >= 48 px`)

Regla crítica de ergonomía en montaña y exterior (Constitución `A14` y `02..05`):

- **Valor normativo**:
  - **Botones de acción principal (CTA)** (`Iniciar ruta`, `Ver detalles`, `Guardar ruta`, `Ver todas las actividades`, `Ver en mapa`, `Crear publicación`, `Aplicar filtros`) y controles primarios de navegación/barra: **altura `>= 48 px` y anchura `>= 48 px`** (`getBoundingClientRect().height >= 48 && width >= 48`).
  - **Controles interactivos secundarios** (chips, pestañas, botones de acción `Llamar / Cómo llegar / Reservar`): altura efectiva **`>= 44 px`** (`>= 48 px` recomendado en vistas de pista/ruta).
  - **Separación mínima entre controles táctiles contiguos**: **`>= 8 px`** para evitar pulsaciones accidentales con guantes.
- **Cómo lo mide Playwright (`SD-COMP-04`)**:
  ```js
  // Mide getBoundingClientRect() en los botones primarios/CTAs y controles de navegación principales
  // Exige height >= 48 && width >= 48 en los CTAs/controles primarios.
  ```

---

## `SD-COMP-05` · Píldoras de Filtro y Selector de Perfil (`FilterPills`)

- **Valor normativo**:
  - Píldoras horizontales sin truncado ilegible (`white-space: nowrap`), padding horizontal `12px – 18px`, radio `9999px` (o `>= 10px`).
  - El estado seleccionado se distingue simultáneamente por **color de fondo/borde** (`#00A8B5` o borde de `2px`) y **peso tipográfico (`>= 600`)**, nunca solo por un matiz sutil de gris.
- **Cómo lo mide Playwright (`SD-COMP-05`)**:
  Comprueba que los controles con `aria-selected="true"`, `aria-current` o clase activa tengan contraste suficiente (`>= 3.0:1`) y texto legible (`fontSize >= 12px`).

---

## `SD-COMP-06` · Reutilización Obligatoria de `lyai-shared/registry.json`

Antes de escribir cualquier componente nuevo de interfaz, el **Builder** y el **Revisor de UI** deben consultar `$FACTORY_APP_ROOT/lyai-shared/registry.json` (Constitución `A13`):

| Necesidad de UI en proyectos Web (`lyai-dnbculture`, `lyai-prensa`, `lyai-apps`) | Componente en `lyai-shared/registry.json` | Regla en proyectos React Native (`lyai-ski`) |
|---|---|---|
| Carrusel de tarjetas / escaparate | `components/card-carousel` o `components/animate-card-stack` | Implementar con `FlatList` / `ScrollView` + `Reanimated` + `StyleSheet` (sin inyectar Swiper/Tailwind DOM). |
| Tarjeta de catálogo / proyecto con foto `16:9` y CTA | `components/project-card` (CSS puro con variables, sin Tailwind) | Componente RN `StyleSheet` con `Image` + badge + metadatos reales. |
| Hero de marca con píldora, titular y doble CTA | `components/block-hero` (CSS puro, sin dependencias) | Cabecera RN con `expo-linear-gradient` sobre fotografía real. |
| Galería a pantalla completa | `components/morph-gallery` | Galería RN con `FlatList` paginado. |
| Bento / métricas y pronóstico | `components/ink-orbit-features` | Tarjetas RN de métricas (`Impresiones`, `Clics`, `CTR`) y curva SVG (`react-native-svg`). |

- **Cómo lo mide el Revisor de UI (`SD-COMP-06`)**:
  Verifica en el diff que no se duplique en un proyecto web un componente existente en `lyai-shared/registry.json` ni se introduzcan dependencias prohibidas (`tailwindcss`, `shadcn`, `lucide-react`, `framer-motion`) dentro de un cliente React Native (`StyleSheet`).
