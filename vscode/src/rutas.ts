/** rutas · every filesystem location the extension uses, mirroring nucleo/rutas.py.
 *  No absolute path is hard-coded: values come from the `factoria.*` settings (pushed in with
 *  configurar()) or from the same environment variables the Python core reads. */
import * as os from 'os';
import * as path from 'path';

export interface AjustesRutas {
  home?: string;
  stateDir?: string;
  appRoot?: string;
  wikiPages?: string;
  previewBaseUrl?: string;
  workspaceFolder?: string;
}

let ajustes: AjustesRutas = {};

export function configurar(a: AjustesRutas): void {
  ajustes = { ...a };
}

const env = (k: string): string => (process.env[k] || '').trim();
const primero = (...v: (string | undefined)[]): string => (v.find((x) => !!x && x.trim()) || '').trim();

export function factoryHome(): string {
  return primero(ajustes.home, env('FACTORY_HOME'), ajustes.workspaceFolder) || process.cwd();
}

export function stateDir(): string {
  const v = primero(ajustes.stateDir, env('FACTORY_STATE_DIR'), env('FACTORY_STATE_ROOT'));
  if (v) return v;
  const xdg = env('XDG_STATE_HOME');
  return xdg ? path.join(xdg, 'lyai-factory') : path.join(factoryHome(), '.factory-state');
}

export function vetoFile(): string {
  return env('AURELIUS_VETO_FILE') || path.join(stateDir(), 'veto.json');
}

export function appRoot(): string {
  return primero(ajustes.appRoot, env('FACTORY_APP_ROOT')) || path.join(path.dirname(factoryHome()), 'app');
}

export function wikiPages(): string {
  return primero(ajustes.wikiPages, env('FACTORY_WIKI_PAGES')) || path.join(path.dirname(factoryHome()), 'wiki', 'pages');
}

export function previewBaseUrl(): string {
  return primero(ajustes.previewBaseUrl, env('FACTORY_PREVIEW_URL')).replace(/\/+$/, '');
}

/** CLI that toggles the factory master switch; defaults to the core script. */
export function interruptorCmd(): { cmd: string; pre: string[] } {
  const custom = env('FACTORY_SWITCH_CMD');
  if (custom) return { cmd: custom, pre: [] };
  return { cmd: 'python3', pre: [path.join(factoryHome(), 'nucleo', 'interruptor.py')] };
}

export const home = (): string => os.homedir();
