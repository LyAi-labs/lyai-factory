import * as vscode from 'vscode';
import { FactoriaPanelProvider } from './panelProvider';
import { NeuralGraphProvider } from './neuralGraphProvider';
import { registrarInterruptor } from './interruptor';
import * as rutas from './rutas';
import { abrirPreview } from './preview';

function cargarAjustes(): void {
  const c = vscode.workspace.getConfiguration('factoria');
  rutas.configurar({
    home: c.get<string>('home'), stateDir: c.get<string>('stateDir'), appRoot: c.get<string>('appRoot'),
    wikiPages: c.get<string>('wikiPages'), previewBaseUrl: c.get<string>('previewBaseUrl'),
    workspaceFolder: vscode.workspace.workspaceFolders?.[0]?.uri.fsPath,
  });
}


let provider: FactoriaPanelProvider | undefined;
let neuralProvider: NeuralGraphProvider | undefined;

export function activate(context: vscode.ExtensionContext) {
  cargarAjustes();
  context.subscriptions.push(vscode.workspace.onDidChangeConfiguration((e) => { if (e.affectsConfiguration('factoria')) cargarAjustes(); }));
  provider = new FactoriaPanelProvider(context.extensionUri);
  neuralProvider = new NeuralGraphProvider(context.extensionUri);

  context.subscriptions.push(neuralProvider);
  registrarInterruptor(context);

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(
      FactoriaPanelProvider.viewType,
      provider,
      {
        webviewOptions: {
          retainContextWhenHidden: true,
        },
      }
    )
  );

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(
      'factoria.neuralGraph',
      neuralProvider,
      {
        webviewOptions: {
          retainContextWhenHidden: true,
        },
      }
    )
  );

  context.subscriptions.push(
    vscode.window.registerWebviewViewProvider(
      'factoria.neuralGraphPrimary',
      neuralProvider,
      {
        webviewOptions: {
          retainContextWhenHidden: true,
        },
      }
    )
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.abrir', () => {
      vscode.commands.executeCommand('factoria.panel.focus');
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.recargar', () => {
      if (provider) {
        provider.updateWebview();
        vscode.window.showInformationMessage('Factoría LyAi: Estado recargado.');
      }
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.neuralGraph.recargar', async () => {
      if (neuralProvider) {
        await neuralProvider.recargar();
        vscode.window.showInformationMessage('Factoría LyAi: Neural Graph recargado.');
      }
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.siguiente', async () => {
      vscode.window.showInformationMessage('Factoría LyAi: Procesando siguiente tarea...');
      if (provider) {
        await provider.updateWebview();
      }
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.diagramaLive', () => {
      abrirPreview();
    })
  );

  context.subscriptions.push(
    vscode.commands.registerCommand('factoria.exportarDossier', async () => {
      const taskId = await vscode.window.showInputBox({
        prompt: 'Introduce el ID de la tarea para generar su dossier Runbook',
        placeHolder: 'ej. t-canvas-3d-layouts',
      });
      if (taskId) {
        vscode.commands.executeCommand('factoria.panel.focus');
        vscode.window.showInformationMessage(`Factoría: Generando dossier técnico para ${taskId}...`);
      }
    })
  );
}

export function deactivate() {
  if (provider) {
    provider.dispose();
  }
  if (neuralProvider) {
    neuralProvider.dispose();
  }
}
