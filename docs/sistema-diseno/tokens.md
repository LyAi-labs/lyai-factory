# Tokens del Sistema de Diseño de LyAi (`SD-TOK-*`)

Extraídos del Moodboard oficial (`00_PRIMARY_VISUAL_TARGET.png`), los 5 paneles de referencia (`01..05`), `design_guidelines.json` y `DESIGN.md`. Cada token incluye su **valor normativo** y **cómo lo mide Playwright** en el navegador real.

---

## `SD-TOK-01` · Superficies Duales (Operación Alpina Oscura vs Editorial Clara)

La arquitectura visual de LyAi combina deliberadamente dos familias de superficie según la función de la pantalla:

| Modo de superficie | Pantallas donde aplica | Token / Valor HEX y RGB | Regla normativa |
|---|---|---|---|
| **Operación / Cartografía Oscura** (`surface-ops-dark`) | Route Studio (`RS-01..04`), cabeceras de Servicios/LBL (`MS-02`, `MS-03`, `LBL-01..03`, `LBL-05`), Asistente de Voz | Lienzo `#081521` – `#0F2132` (`rgb(8,21,33)` .. `rgb(15,33,50)`); tarjetas/paneles `#112638` – `#163247` (`rgba(17,38,56,0.92)`) | **Prohibido el negro puro `#000000`** (`rgb(0,0,0)`) como superficie principal. El fondo oscuro debe tener componente azul noche (`B > R` en RGB o luminancia `0.005 <= L <= 0.06`). |
| **Editorial / Descubrimiento Claro** (`surface-editorial-light`) | Cuerpo de Servicios (`MS-01..03`), listas de Escaparate LBL (`LBL-01`, `LBL-02`, `LBL-04`), tarjetas de analítica (`LBL-07`) | Lienzo `#F4F8FA` – `#FFFFFF` (`rgb(244,248,250)` .. `rgb(255,255,255)`); tarjeta secundaria `#EDF4F7` | Luminancia relativa `L >= 0.85` en contenedores editoriales claros, con bordes sutiles `rgba(10, 22, 34, 0.08)`. |

- **Cómo lo mide Playwright (`SD-TOK-01`)**:
  ```js
  // En page.evaluate(): inspecciona getComputedStyle(document.body).backgroundColor y contenedores principales
  // Falla si la superficie principal es rgb(0, 0, 0) puro o carece de contraste con el texto primario.
  ```

---

## `SD-TOK-02` · Acento Turquesa / Cian Alpino y Semántica Cromática

| Token | Valor HEX / RGB | Uso obligatorio |
|---|---|---|
| `--lyai-accent-primary` | `#00A8B5` – `#0891B2` (`rgb(0, 168, 181)`) | Botones CTA primarios (`Iniciar ruta`, `Ver detalles`, `Guardar ruta`, `Ver en mapa`, `Crear publicación`, `Aplicar filtros`), píldora activa, trazado principal de ruta e indicadores de perfil. |
| `--lyai-accent-soft` | `#E0F5F7` / `rgba(0, 168, 181, 0.14)` | Fondos de píldoras informativas (`ROUTE STUDIO`, `MOUNTAIN SERVICES`, `LIVE BUSINESS LEDGER`, `+12%`) y chips seleccionados sobre fondo claro. |
| `--lyai-navy-authority` | `#0A1622` / `#1A253D` | Cabeceras institucionales, pines cartográficos y texto principal sobre fondo claro. |
| `--lyai-semantic-open` | `#10B981` / `#4FA76F` | Indicador de estado horario abierto (`Abierto · 12:00 - 22:00`) o pista/remonte operativo. |
| `--lyai-semantic-warning` | `#F59E0B` / `#B89048` | Pistas/rutas de precaución, meteorología adversa o valoración en estrella (`★ 4.8`). |
| `--lyai-semantic-danger` | `#EF4444` / `#CC4B37` | Alertas oficiales de seguridad (LAL), cierres de pista/remonte y errores bloqueantes. |

- **Cómo lo mide Playwright (`SD-TOK-02`)**:
  Comprueba que los botones primarios visibles tengan un `backgroundColor` o `backgroundImage` distinto de transparente y un ratio de contraste texto/fondo `>= 4.5:1` (`>= 3.0:1` si `fontSize >= 18px` y `fontWeight >= 600`).

---

## `SD-TOK-03` · Contraste de Texto y Prohibición de Grises Lavados

| Rol de texto | Sobre superficie clara (`#F4F8FA..#FFFFFF`) | Sobre superficie oscura (`#081521..#163247`) | Umbral mínimo WCAG 2.1 |
|---|---|---|---|
| **Texto primario (títulos, nombres, métricas)** | `#0A1622` – `#1A253D` | `#F8FAFC` – `#FFFFFF` | **Contraste `>= 7.0:1` (AAA)** |
| **Texto secundario (distancia, horario, subtítulo)** | `#334155` – `#475569` | `#94A3B8` – `#CBD5E1` | **Contraste `>= 4.5:1` (AA)** |
| **Texto grande (`>= 18px` bold o `>= 24px`)** | `#0A1622` – `#334155` | `#E2E8F0` – `#FFFFFF` | **Contraste `>= 3.0:1`** |

- **Cómo lo mide Playwright (`SD-TOK-03`)**:
  Recorre los nodos de texto visibles (`innerText.trim().length > 0`), resuelve el color efectivo del texto y el `backgroundColor` del ancestro opaco más cercano, calcula la luminancia relativa WCAG 2.1 `(L1 + 0.05) / (L2 + 0.05)` y verifica que al menos el **90 %** de los textos visibles superen el umbral (`4.5:1` en texto normal, `3.0:1` en texto grande).

---

## `SD-TOK-04` · Tipografía y Escalado Legible

| Rol tipográfico | Familias admitidas | Tamaño móvil (`390×844`) | Peso (`font-weight`) | `line-height` |
|---|---|---|---|---|
| **Display / Hero de pantalla** | `Outfit`, `HDColton`, `Inter`, `Manrope`, `system-ui` | `22px – 28px` (`1.375rem – 1.75rem`) | `600 – 700` | `1.20 – 1.35` |
| **Título de sección (`Cerca de ti`, `Perfil de la ruta`)** | `Outfit`, `HDColton`, `Inter`, `Manrope` | `17px – 20px` | `600 – 700` | `1.25 – 1.40` |
| **Título de tarjeta (`Le Tremplin`, `Cerveza 2x1`)** | `Outfit`, `Inter`, `Manrope` | `15px – 18px` | `600 – 700` | `1.30 – 1.45` |
| **Cuerpo y controles (`Iniciar ruta`, descripciones)** | `Manrope`, `Inter`, `system-ui` | **`>= 14px`** (`0.875rem`) | `400 – 600` | `1.40 – 1.60` |
| **Metadatos, chips y badges (`OFERTA`, `300 m`)** | `Manrope`, `Inter`, `JetBrains Mono` | **`>= 11px`** (`0.6875rem`) | `500 – 700` | `1.15 – 1.35` |
| **Métricas numéricas (`12.4 km`, `+620 m`, `12.466`)** | `Outfit`, `JetBrains Mono`, `Inter` (`tabular-nums`) | `14px – 22px` | `600 – 700` | `1.10 – 1.30` |

- **Cómo lo mide Playwright (`SD-TOK-04`)**:
  Verifica con `getComputedStyle(el).fontSize` que ningún texto informativo visible tenga `fontSize < 11px` y que el tamaño mediano del cuerpo/controles sea `>= 14px`.

---

## `SD-TOK-05` · Radios de Borde Jerárquicos (`border-radius`)

| Elemento | Valor normativo | Regla de anidamiento |
|---|---|---|
| **Tarjeta principal / Panel flotante** | `16px – 24px` (o `0px` en tema editorial estricto PDS web) | Si la tarjeta exterior usa `20px – 24px`, la miniatura o imagen interna usa `12px – 16px` (`r_ext - padding`). |
| **Botón CTA primario y píldoras (`pill`)** | `9999px` (`>= 20px` o `50%` de la altura) | Esquinas completamente redondeadas en CTAs de acción (`Iniciar ruta`, `Ver en mapa`, `Crear publicación`) y chips de filtro. |
| **Botón de icono circular / Hub central** | `50%` (`9999px`) | Círculo perfecto (`width === height`). |

- **Cómo lo mide Playwright (`SD-TOK-05`)**:
  Inspecciona `getComputedStyle(el).borderTopLeftRadius` en botones primarios y tarjetas para comprobar consistencia geométrica.

---

## `SD-TOK-06` · Sombras Atmosféricas y Elevación Contenida (`box-shadow`)

- **Valor normativo**:
  - Superficies claras: `0 8px 24px rgba(10, 22, 34, 0.06)` a `0 12px 32px rgba(10, 22, 34, 0.10)`.
  - Superficies oscuras / paneles sobre mapa: `0 12px 36px rgba(0, 0, 0, 0.38)` con borde sutil `1px solid rgba(255, 255, 255, 0.10)`.
  - **Prohibido**: resplandores neón (`blur > 64px` con color saturado en tarjetas de contenido) o `backdrop-filter: blur()` superior a `20px` que degrade el rendimiento en móvil.
- **Cómo lo mide Playwright (`SD-TOK-06`)**:
  Comprueba `getComputedStyle(el).boxShadow` y `backdropFilter` en contenedores y tarjetas.

---

## `SD-TOK-07` · Escala de Espaciado y Ritmo (`4px / 8px Grid`)

- **Valor normativo**:
  - Escala permitida: `4px`, `8px`, `12px`, `16px`, `20px`, `24px`, `32px`, `40px`, `48px`.
  - Margen lateral del contenedor móvil (`390px` de ancho): `16px – 20px` a cada lado.
  - Padding interno de tarjetas: `12px – 20px`.
  - Separación vertical/horizontal entre tarjetas o filas: `10px – 16px`.
- **Cómo lo mide Playwright (`SD-TOK-07`)**:
  Comprueba que el contenido principal en móvil tenga margen/padding respecto al borde del viewport (`rect.left >= 12` salvo mapas o héroes sangrados a pantalla completa `edge-to-edge`).

---

## `SD-TOK-08` · Ausencia de Desbordamiento Horizontal (`overflow-x`)

- **Valor normativo**:
  - En móvil (`390×844`) y escritorio (`1440×900`), el documento no puede desbordar horizontalmente: `document.documentElement.scrollWidth <= window.innerWidth + 1`.
- **Cómo lo mide Playwright (`SD-TOK-08`)**:
  ```js
  const overflowPx = document.documentElement.scrollWidth - window.innerWidth;
  assert(overflowPx <= 1);
  ```
