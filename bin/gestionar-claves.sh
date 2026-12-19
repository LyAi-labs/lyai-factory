#!/bin/bash
# gestionar-claves.sh · Gestión Segura de Credenciales y Pool Multi-Proveedor
#
# Cumple la Regla Global 6: Prohibición absoluta de pedir o admitir credenciales en chat.
# Las claves se solicitan de forma interactiva con lectura oculta (read -s) y se
# almacenan en $FACTORY_SECRETS_DIR (por defecto <estado>/secrets, 0700) con permisos 600.
#
# Uso: bin/gestionar-claves.sh [listar | agregar | probar]

set -euo pipefail

FACTORY_HOME="${FACTORY_HOME:-$(cd "$(dirname "$0")/.." && pwd)}"
if [ -n "${XDG_STATE_HOME:-}" ]; then _ESTADO_DEF="$XDG_STATE_HOME/lyai-factory"; else _ESTADO_DEF="$FACTORY_HOME/.factory-state"; fi
SECRETS_DIR="${FACTORY_SECRETS_DIR:-${FACTORY_STATE_DIR:-${FACTORY_STATE_ROOT:-$_ESTADO_DEF}}/secrets}"
CANDIDATES_FILE="${SECRETS_DIR}/gemini-candidates.env"

(umask 077; mkdir -p "$SECRETS_DIR")
chmod 700 "$SECRETS_DIR"
[ -f "$CANDIDATES_FILE" ] || (umask 077; touch "$CANDIDATES_FILE")
chmod 600 "$CANDIDATES_FILE"

accion="${1:-menu}"

contar_claves() {
    (grep -E '^(GEMINI_API_KEY|GOOGLE_API_KEY|GEMINI_KEY)=' "$CANDIDATES_FILE" 2>/dev/null || true) | wc -l
}

listar_claves() {
    echo "═══════════════════════════════════════════════════════════"
    echo "POOL DE CREDENCIALES MULTI-PROVEEDOR (Google Gemini)"
    echo "═══════════════════════════════════════════════════════════"
    n=$(contar_claves)
    echo "Fichero: $CANDIDATES_FILE (permisos $(stat -c '%a' "$CANDIDATES_FILE"))"
    echo "Claves activas en pool: $n"
    if [ "$n" -gt 0 ]; then
        echo ""
        echo "Identificadores de claves (primeros y últimos 4 caracteres):"
        grep -E '^(GEMINI_API_KEY|GOOGLE_API_KEY|GEMINI_KEY)=' "$CANDIDATES_FILE" | while read -r line; do
            val=$(echo "$line" | cut -d'=' -f2 | tr -d '"'\''')
            len=${#val}
            if [ "$len" -gt 8 ]; then
                echo "  • ${val:0:4}...${val: -4} (longitud: $len)"
            else
                echo "  • [clave corta / oculta]"
            fi
        done
    fi
    echo "═══════════════════════════════════════════════════════════"
}

agregar_clave() {
    echo "═══════════════════════════════════════════════════════════"
    echo "ALTA SEGURA DE CLAVE (Lectura Oculta - Regla 6)"
    echo "═══════════════════════════════════════════════════════════"
    echo -n "Introduce la nueva API Key de Google Gemini: "
    read -r -s nueva_clave
    echo ""
    nueva_clave=$(echo "$nueva_clave" | tr -d '[:space:]' | tr -d '"' | tr -d "'")
    if [ -z "$nueva_clave" ] || [ ${#nueva_clave} -lt 20 ]; then
        echo "⚠️ Error: La clave introducida parece inválida o demasiado corta."
        exit 1
    fi

    # Comprobar si ya existe
    if grep -q "$nueva_clave" "$CANDIDATES_FILE" 2>/dev/null; then
        echo "ℹ️ Esta clave ya existe en el pool de candidatos."
        exit 0
    fi

    # Validar conectividad con Google Gemini API
    echo "Probando clave contra endpoint de Gemini 2.5-flash..."
    test_url="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${nueva_clave}"
    test_body='{"contents":[{"parts":[{"text":"ping"}]}]}'
    http_code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$test_url" \
        -H "Content-Type: application/json" -d "$test_body" 2>/dev/null || echo "000")

    if [ "$http_code" -eq 200 ]; then
        echo "✅ Validación exitosa (HTTP 200)."
    elif [ "$http_code" -eq 429 ]; then
        echo "⚠️ Clave válida pero actualmente en cuota agotada (HTTP 429). Se registrará para cuando reponga."
    else
        echo "❌ Advertencia: La API devolvió código HTTP $http_code. ¿Deseas guardarla igualmente? (s/n): "
        read -r resp
        if [ "$resp" != "s" ] && [ "$resp" != "S" ]; then
            echo "Operación cancelada."
            exit 1
        fi
    fi

    echo "GEMINI_API_KEY=\"$nueva_clave\"" >> "$CANDIDATES_FILE"
    chmod 600 "$CANDIDATES_FILE"
    echo "✅ Clave añadida correctamente al pool seguro."
}

probar_pool() {
    echo "═══════════════════════════════════════════════════════════"
    echo "TEST DE SALUD DEL POOL DE CANDIDATOS"
    echo "═══════════════════════════════════════════════════════════"
    idx=1
    grep -E '^(GEMINI_API_KEY|GOOGLE_API_KEY|GEMINI_KEY)=' "$CANDIDATES_FILE" | while read -r line; do
        val=$(echo "$line" | cut -d'=' -f2 | tr -d '"'\''')
        test_url="https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key=${val}"
        test_body='{"contents":[{"parts":[{"text":"ping"}]}]}'
        code=$(curl -s -o /dev/null -w "%{http_code}" -X POST "$test_url" \
            -H "Content-Type: application/json" -d "$test_body" 2>/dev/null || echo "000")
        if [ "$code" -eq 200 ]; then
            status="✅ ACTIVA (HTTP 200)"
        elif [ "$code" -eq 429 ]; then
            status="⏳ CUOTA AGOTADA / RATE LIMIT (HTTP 429)"
        else
            status="❌ ERROR (HTTP $code)"
        fi
        echo "Clave #$idx (${val:0:4}...${val: -4}): $status"
        idx=$((idx + 1))
    done
    echo "═══════════════════════════════════════════════════════════"
}

case "$accion" in
    listar)
        listar_claves
        ;;
    agregar)
        agregar_clave
        ;;
    probar)
        probar_pool
        ;;
    menu|*)
        echo "1) Listar claves activas"
        echo "2) Añadir nueva clave de forma oculta"
        echo "3) Probar salud del pool"
        echo -n "Selecciona opción [1-3]: "
        read -r opt
        case "$opt" in
            1) listar_claves ;;
            2) agregar_clave ;;
            3) probar_pool ;;
            *) echo "Opción no válida." ;;
        esac
        ;;
esac
