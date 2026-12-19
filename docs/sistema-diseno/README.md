# Sistema de Diseño de LyAi en el Brain (`docs/sistema-diseno/`)

**Versión** 1.0 · 2026-11-04 · Autoridad visual y vara de medir obligatoria para el **Revisor de UI**, el **Revisor de UX**, el **Builder** y el **Verificador visual (Playwright)** de la Factoría IA de LyAi.

---

## 1. Propósito y regla de oro

En la Factoría IA de LyAi, la calidad visual y de interacción no se evalúa por opinión subjetiva ni por «se parece». Se mide contra este **Sistema de Diseño en el Brain**, donde cada regla tiene:
1. **Un identificador canónico** (`SD-TOK-*`, `SD-COMP-*`, `SD-NAV-*`, `SD-EXT-*`).
2. **Un umbral cuantitativo explícito** (en `px`, ratio de contraste WCAG 2.1, porcentaje de viewport o expresión cromática).
3. **Un procedimiento de medición reproducible con Playwright** (`nucleo/medir_ui.py`).

> **Diferencia entre Mockup y Sistema de Diseño (regla de Ignacio, T10/T12)**:
> - El paso **Mockup** (`dev-xplain`) se usa **únicamente para pantallas nuevas** como puerta de aprobación previa de Ignacio antes de redactar la spec.
> - La **vara de medir** de toda entrega visual (nueva o existente) es este **Sistema de Diseño (`docs/sistema-diseno/`)** junto con las capturas reales antes/después tomadas con Playwright en `Tu OK`.

---

## 2. Fuentes de autoridad visual y jerarquía

1. **Lámina maestra y Moodboard oficial**:
   - El moodboard y la lámina `00_PRIMARY_VISUAL_TARGET.png` del proyecto que adopte este sistema (no se distribuyen con este repositorio).
   - Manda sobre identidad visual, paleta dual (superficies oscuras operativas vs superficies claras editoriales), jerarquía tipográfica, proporciones de tarjetas, navegación espacial y coherencia entre herramientas.
2. **Recortes focalizados y referencia funcional (`reference/01..05`)**:
   - `01_LBL_FUNCTIONAL_REFERENCE.png` — Cobertura funcional del escaparate comercial LBL (filtros por estación/zona/categoría, tarjetas de ofertas y eventos, ficha de establecimiento, área privada y analítica).
   - `02_ROUTE_STUDIO_PANEL.png` — Route Studio: mapa 3D/topográfico dominante (`RS-01`), planificador oscuro con origen/destino/paradas y perfiles `Rápida | Equilibrada | Técnica` (`RS-02`), y detalle con perfil altimétrico y puntos de interés (`RS-03`).
   - `03_MOUNTAIN_SERVICES_PANEL.png` — Servicios: buscador sobre hero alpino, accesos circulares por categoría (`Restaurantes`, `Alojamientos`, `Actividades`, `Transporte`), tarjetas «Cerca de ti», ficha con `Llamar / Cómo llegar / Reservar` y listado con filtros temporales (`Hoy`, `Mañana`, `Esta semana`).
   - `04_LBL_PANEL.png` — LBL en el nuevo lenguaje visual: escaparate con tarjeta hero `OFERTA` + lista `Cerca de ti`, detalle de evento con CTA `Ver en mapa` y panel de propietarios `Mi negocio` (`Resumen`, `Publicaciones`, `Analítica` con `Impresiones`, `Clics`, `CTR`).
   - `05_SPATIAL_NAVIGATION_PANEL.png` — Navegación espacial sin barras intrusivas: Hub central con las 3 herramientas (`Rutas`, `Servicios`, `LBL`), gestos con alternativa táctil visible (`Toca`, `Mantén`, `Desliza`, `Voz`) y asistente conversacional.
3. **Biblioteca de componentes compartidos de la casa**:
   - `$FACTORY_APP_ROOT/lyai-shared/registry.json` — Catálogo de 74 componentes verificados para aplicaciones web de LyAi (`lyai-dnbculture`, `lyai-prensa`, `lyai-apps`, etc.).

---

## 3. Estructura de este directorio

| Fichero | Contenido | Identificadores |
|---|---|---|
| [`tokens.md`](tokens.md) | Paleta dual (operación oscura vs editorial clara), acento turquesa/cian, contraste WCAG, tipografía, radios, sombras, espaciado y prohibición de scroll horizontal | `SD-TOK-01` .. `SD-TOK-08` |
| [`componentes.md`](componentes.md) | Tarjeta con foto, Hub espacial, panel/bottom-sheet sobre mapa, botón para guantes (`>= 48 px`), píldoras de filtro y matriz de reutilización de `lyai-shared/registry.json` | `SD-COMP-01` .. `SD-COMP-06` |
| [`navegacion-y-pista.md`](navegacion-y-pista.md) | Patrones de navegación (3 herramientas + territorio + equivalencia táctil de gestos/voz) y reglas de uso en exterior/pista (guantes `>= 48 px`, sol directo `>= 4.5:1` / `>= 7:1`, una mano en zona de pulgar, baja carga cognitiva) | `SD-NAV-01` .. `SD-NAV-04`, `SD-EXT-01` .. `SD-EXT-04` |
| [`reglas-medibles.json`](reglas-medibles.json) | Definición estructurada legible por máquina de todas las reglas y sus sondas Playwright para `nucleo/medir_ui.py` | Todos (`SD-*`) |

---

## 4. Cómo se ejecuta la medición automática (`nucleo/medir_ui.py`)

```bash
# Medir una aplicación servida en un directorio estático o URL real y emitir veredicto.json:
python3 $FACTORY_HOME/nucleo/medir_ui.py \
  --dir /path/to/built/app \
  --captura-salida /tmp/captura-ui.png \
  --salida /tmp/veredicto-ui.json

# Validar que el veredicto cumple el contrato oficial de la Factoría:
python3 $FACTORY_HOME/nucleo/validar-veredicto.py /tmp/veredicto-ui.json
```
