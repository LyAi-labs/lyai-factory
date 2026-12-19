#!/usr/bin/env python3
"""entorno · Saneamiento estricto de variables de entorno para subprocesos de la Factoria.

Adaptado del patron SCRUB_ENV (harness2): antes de lanzar builders, revisores o comandos de
verificacion en worktrees, purga credenciales de APIs externas, tokens de VCS/mensajeria y
secretos de BD/cloud que el subproceso no necesita. Mantiene solo lo imprescindible para el
entorno de ejecucion y las claves autorizadas explicitamente en `keep`.
"""
from collections.abc import Iterable, Mapping
import os

SCRUB_ENV = frozenset(
    {
        # Proveedores LLM de pago por uso (la Factoria usa planes mensuales / local)
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "ANTHROPIC_AUTH_TOKEN",
        "ANTHROPIC_BASE_URL",
        "ANTHROPIC_BEDROCK_BASE_URL",
        "CLAUDE_CODE_USE_BEDROCK",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "GOOGLE_GENERATIVE_AI_API_KEY",
        "OPENROUTER_API_KEY",
        "DEEPSEEK_API_KEY",
        "MISTRAL_API_KEY",
        "GROQ_API_KEY",
        # VCS, paquetes, contenedores y mensajeria
        "GITHUB_TOKEN",
        "GH_TOKEN",
        "GITLAB_TOKEN",
        "NPM_TOKEN",
        "PYPI_API_TOKEN",
        "HF_TOKEN",
        "HUGGING_FACE_HUB_TOKEN",
        "DOCKER_PASSWORD",
        "SLACK_BOT_TOKEN",
        "SLACK_WEBHOOK_URL",
        "TELEGRAM_BOT_TOKEN",
        "TG_BOT_TOKEN",
        "JIRA_API_TOKEN",
        # Cloud, correo, pagos y bases de datos
        "AWS_ACCESS_KEY_ID",
        "AWS_SECRET_ACCESS_KEY",
        "AWS_SESSION_TOKEN",
        "AWS_BEARER_TOKEN_BEDROCK",
        "PGPASSWORD",
        "DATABASE_URL",
        "RAG_PG_DSN",
        "POSTGRES_PASSWORD",
        "REDIS_PASSWORD",
        "STRIPE_SECRET_KEY",
        "BREVO_API_KEY",
        "SMTP_PASSWORD",
        "SMTP_PASS",
    }
)

# Claves autorizadas por motor cuando un rol lanza un subproceso.
# Por defecto vacias porque los motores de la Factoria usan sesion/plan mensual o gateway local.
CLAVES_POR_MOTOR = {
    "gemini": (),
    "claude": (),
    "qwen": (),
    "verificador": (),
}


def scrub_env(
    base_env: Mapping[str, str] | None = None,
    *,
    keep: Iterable[str] = (),
    extra: Mapping[str, str] | None = None,
    motor: str | None = None,
) -> dict[str, str]:
    """Devuelve una copia limpia del entorno sin las claves sensibles de SCRUB_ENV.

    - `keep`: nombres de variable a conservar si estan presentes en `base_env`.
    - `motor`: si se indica y existe en CLAVES_POR_MOTOR, suma sus claves permitidas a `keep`.
    - `extra`: variables adicionales a inyectar al final (p. ej. FACTORY_WORKTREE, CI, PATH).
    """
    src = os.environ if base_env is None else base_env
    permitidas = set(keep)
    if motor:
        permitidas.update(CLAVES_POR_MOTOR.get(motor, ()))
    descartar = SCRUB_ENV - permitidas
    limpio = {k: v for k, v in src.items() if k not in descartar}
    if extra:
        limpio.update(extra)
    return limpio
