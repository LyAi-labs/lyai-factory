import * as vscode from 'vscode';
import * as rutas from './rutas';

export function abrirPreview(): void {
  const url = rutas.previewBaseUrl();
  if (!url) { vscode.window.showWarningMessage('Factoría: configure factoria.previewBaseUrl (or FACTORY_PREVIEW_URL) to open the live diagram.'); return; }
  vscode.env.openExternal(vscode.Uri.parse(url + '/'));
}
