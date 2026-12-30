# Vigía

**Un copiloto para tu PC con Windows: ve tu pantalla, te contesta, dibuja encima y mueve el mouse. Pregunta antes de hacer algo que no se deshace.**

*A Windows screen copilot that runs on your own Claude Code session. It sees the screen, answers, draws on top of it and uses the mouse and keyboard, and it asks before anything irreversible. Python standard library only. UI and code are in Spanish; issues in English are welcome.*

![Le preguntas, dibuja en tu pantalla y lo hace](docs/vigia.gif)

*Recreación: el orbe y los dibujos son los del programa; la planilla es inventada.*

| Escuchando | Pensando | Actuando | «¿Lo hago?» |
|---|---|---|---|
| ![](docs/escuchando.png) | ![](docs/pensando.png) | ![](docs/actuando.png) | ![](docs/confirmar.png) |

- **«¿Qué es esto?»**: mira la ventana que tienes delante y te lo explica.
- **«Muéstrame dónde»**: dibuja flechas, círculos y pasos numerados encima de cualquier programa.
- **«Abre Chrome y busca flores»**: usa el mouse y el teclado mientras tú miras.
- **Tomas el mouse y para.** También con `Esc` dos veces.
- No instala nada: Python con su biblioteca estándar y PowerShell.

## Probarlo

Necesitas Windows 10 u 11, Python 3.11 o más y Edge. Para las respuestas de verdad, [Claude Code](https://claude.com/claude-code) con tu sesión iniciada: Vigía usa tu plan y no guarda claves.

```powershell
git clone https://github.com/equipoinvisible/vigia; cd vigia
python -m vigia.vivo --demo     # el orbe, con datos inventados
python -m vigia --demo          # el panel, con datos inventados
```

De verdad:

```powershell
python -m vigia.vivo            # el orbe: un clic escucha, doble clic abre la barra para escribir
python -m vigia                 # el panel: Ctrl+Alt+J mira la ventana activa
```

La voz es opcional y no viene incluida: se conecta por `vigia/vivo/cliente.py`. Sin ella, le escribes.

## Lee esto antes de darle tu mouse

Es un modelo de lenguaje moviendo tu computadora. Se puede equivocar.

- Pide permiso, una vez por acción, para enviar, comprar, borrar para siempre, instalar o correr comandos.
- No escribe en campos de contraseña y tapa en negro las ventanas protegidas que reconoce.
- Reconoce los botones por su nombre. **Si un programa no pone nombre a sus botones, puede no darse cuenta de que uno es delicado.**
- Lo que está en pantalla se manda a Claude con tu cuenta cuando se lo pides. Cierra lo que no quieras mandar.
- No lo uses con tu banco abierto, ni en una computadora ajena.

Los ajustes están comentados en `vigia/ajustes.py` y se cambian con `--config mis-ajustes.json`.

## Pruebas

```powershell
python -B -m unittest discover -s tests
```

127 pruebas con una pantalla y un Claude simulados. No mueven tu mouse.

## Licencia

MIT. Es un proyecto independiente, no es de Anthropic.
