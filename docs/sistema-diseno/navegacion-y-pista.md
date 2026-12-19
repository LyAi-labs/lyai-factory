# Patrones de Navegación y Reglas de Pista / Exterior (`SD-NAV-*` y `SD-EXT-*`)

Documenta los patrones de navegación transversal y las **4 reglas ergonómicas de pista y entorno adverso** (guantes, sol directo, una sola mano y baja fricción cognitiva) exigidas por la Constitución (`A14`, `A15`) y el Moodboard oficial. Todas las reglas tienen su sonda automática en Playwright (`nucleo/medir_ui.py`).

---

## 1. Patrones de Navegación (`SD-NAV-01` .. `SD-NAV-04`)

### `SD-NAV-01` · Tres Herramientas, Un Solo Territorio
- **Regla**: La aplicación organiza su navegación principal en torno a tres herramientas conectadas al mismo contexto territorial (estación/municipio activo siempre visible en cabecera):
  1. **Calculador de ruta (`Route Studio`)**
  2. **Servicios (`Mountain Services`)**
  3. **Negocios, Eventos y Experiencias (`LBL · Live Business Ledger`)**
- **Medición Playwright**: Verifica la presencia de navegación estructurada (`nav`, `[role="navigation"]`, barra inferior o Hub central) con etiquetas legibles y contexto territorial visible.

### `SD-NAV-02` · Equivalencia Táctil Visible para Gestos y Voz
- **Regla**: Los gestos (`Toca`, `Mantén`, `Desliza`) y el asistente de voz son aceleradores, **nunca la única vía** para ejecutar una acción o cambiar de sección. Todo gesto o comando por voz tiene un botón o enlace táctil visible en pantalla con nombre accesible (`innerText` o `aria-label`).
- **Medición Playwright**: Comprueba que todo elemento interactivo (`button`, `a[href]`, `[role="button"]`) visible tenga nombre accesible no vacío (`innerText.trim() || aria-label || title`).

### `SD-NAV-03` · Protagonismo Cartográfico e Integración Real
- **Regla**: Ninguna pantalla se implementa como una imagen estática de la lámina de referencia. En vistas cartográficas, el contenedor del mapa es un componente interactivo real y las fichas de servicios/eventos enlazan con su ubicación real (`Ver en mapa` / `Cómo llegar`).
- **Medición Playwright**: Verifica que la interfaz contiene nodos DOM interactivos reales (`button`, `a`, `input`, `canvas`, `svg`) y no consiste en una única imagen plana.

### `SD-NAV-04` · Separación entre Escaparate Público y Área Privada (`Mi negocio`)
- **Regla**: El escaparate público de LBL (`LBL-01..04`) nunca expone formularios de edición ni métricas internas sin autenticación. El panel de propietarios (`LBL-05..07 · Mi negocio`) organiza su navegación interna en tres pestañas claras: `Resumen`, `Publicaciones` y `Analítica` (`Impresiones`, `Clics`, `CTR`).
- **Medición Playwright**: Comprueba que las pestañas y tarjetas de métricas tengan etiquetas explícitas y unidades verificables.

---

## 2. Reglas de Pista y Entorno Adverso (`SD-EXT-01` .. `SD-EXT-04`)

### `SD-EXT-01` · Regla de Guantes (Área Táctil `>= 48×48 px` y Separación `>= 8 px`)
- **Por qué**: Con guantes de esquí o en movimiento nocturno, los objetivos táctiles pequeños (`< 40 px`) o pegados provocan errores continuos de pulsación.
- **Umbral obligatorio**:
  - **CTAs principales y controles primarios**: `height >= 48 px` y `width >= 48 px`.
  - **Resto de botones/controles táctiles principales**: al menos el **80 %** de los botones de acción primaria miden `>= 44 px` de alto (y `>= 48 px` en los CTAs de ruta/acción principal).
  - **Separación entre botones contiguos**: `>= 8 px`.
- **Cómo lo mide Playwright (`SD-EXT-01`)**:
  En viewport móvil (`390×844`), mide `getBoundingClientRect()` de los botones primarios/CTAs y controles de navegación. Si el CTA principal mide `< 48 px` de alto o ancho, emite hallazgo con las dimensiones exactas en `px`.

### `SD-EXT-02` · Regla de Sol Directo en Alta Montaña (Contraste `>= 4.5:1` / `>= 7.0:1` y Opacidad `>= 0.85`)
- **Por qué**: Bajo luz solar directa sobre nieve (alta reflectancia ambiental), los textos con bajo contraste o semitransparentes (`opacity < 0.7`) se vuelven invisibles.
- **Umbral obligatorio**:
  - Ratio de contraste WCAG 2.1 del texto informativo respecto a su fondo efectivo: **`>= 4.5:1`** (y **`>= 7.0:1`** recomendado para datos críticos de ruta, cotas, tiempos y alertas).
  - Opacidad computada (`getComputedStyle(el).opacity`) de títulos, métricas y botones: **`>= 0.85`**.
- **Cómo lo mide Playwright (`SD-EXT-02`)**:
  Calcula en el DOM real la luminancia relativa de los textos visibles frente al fondo opaco más cercano y reporta el porcentaje de cumplimiento (`>= 90 %` de los elementos de texto por encima del umbral WCAG AA) y el contraste mínimo medido.

### `SD-EXT-03` · Regla de Una Sola Mano (Zona de Pulgar en los 2/3 Inferiores del Viewport Móvil)
- **Por qué**: El usuario sostiene bastones o equipamiento con una mano y opera el teléfono con el pulgar de la otra mano.
- **Umbral obligatorio**:
  - En móvil (`390×844`), el **CTA primario de la vista** (`Iniciar ruta`, `Ver detalles`, `Guardar ruta`, `Ver en mapa`, `Crear publicación`) o la **barra/Hub de navegación principal** debe situarse en los **dos tercios inferiores del viewport** (`rect.bottom >= viewportHeight * 0.33`, idealmente `rect.top >= viewportHeight * 0.45`).
- **Cómo lo mide Playwright (`SD-EXT-03`)**:
  Localiza en viewport `390×844` los controles de navegación y el botón de acción principal y comprueba su coordenada vertical `rect.bottom / window.innerHeight`.

### `SD-EXT-04` · Regla de Cero Fricción Cognitiva en Movimiento (Densidad y Legibilidad Rápida)
- **Por qué**: En exterior o en movimiento, el usuario debe leer el estado clave (distancia, tiempo, desnivel, estado abierto/cerrado o alerta) en **menos de 2 segundos**.
- **Umbral obligatorio**:
  - Tamaño de fuente de datos operativos y botones: **`>= 14 px`** (metadatos secundarios **`>= 11 px`**).
  - Sin desbordamiento horizontal (`overflowX == 0`) ni textos solapados.
- **Cómo lo mide Playwright (`SD-EXT-04`)**:
  Comprueba `fontSize >= 11px` en el 100 % de los textos informativos visibles, mediana de texto de cuerpo/controles `>= 14px` y `scrollWidth <= innerWidth + 1`.
