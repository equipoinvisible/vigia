# Vigía

**English** · [Español](README.es.md)

**A copilot for your Windows PC: it sees your screen, answers you, draws on top of it, and moves the mouse. It asks before doing anything that cannot be undone.**

It speaks English and Spanish: it follows your Windows language, or add `--lang en` or `--lang es`.

![You ask it, it draws on your screen, and does it](docs/vigia-en.gif)

*Recreation: the orb and drawings are from the program; the spreadsheet is made up.*

| Listening | Thinking | Acting | "Should I do it?" |
|---|---|---|---|
| ![](docs/escuchando.png) | ![](docs/pensando.png) | ![](docs/actuando.png) | ![](docs/confirmar.png) |

- **"What is this?"**: looks at the window in front of you and explains it.
- **"Show me where"**: draws arrows, circles, and numbered steps on top of any program.
- **"Open Chrome and search for flowers"**: uses the mouse and keyboard while you watch.
- **Grab the mouse and it stops.** Pressing `Esc` twice stops it too.
- Nothing to install: Python with its standard library and PowerShell.

## Try it

You need Windows 10 or 11, Python 3.11+, and Edge. For real answers, [Claude Code](https://claude.com/claude-code) signed in to your account: Vigía uses your plan and stores no keys.

```powershell
git clone https://github.com/equipoinvisible/vigia; cd vigia
python -m vigia.vivo --demo     # the orb, with made-up data
python -m vigia --demo          # the panel, with made-up data
```

For real:

```powershell
python -m vigia.vivo            # the orb: double click and type; a single click listens if you connect a voice
python -m vigia                 # the panel: Ctrl+Alt+J looks at the active window
```

Voice is optional and not included: it connects through `vigia/vivo/cliente.py`. Without it, you type.

## Read this before handing over your mouse

It is a language model moving your computer. It can make mistakes.

- Asks for permission, once per action, before sending, buying, deleting permanently, installing, or running commands.
- Does not type into password fields and blacks out protected windows it recognizes.
- Recognizes buttons by their name. **If a program does not name its buttons, it may not realize one is sensitive.**
- What is on your screen is sent to Claude through your account when you ask. Close anything you do not want sent.
- Do not use it with your bank open, or on someone else's computer.

Settings are documented in `vigia/ajustes.py` and changed with `--config mis-ajustes.json`.

## Tests

```powershell
python -B -m unittest discover -s tests
```

127 tests using a simulated screen and a simulated Claude. They do not move your mouse.

## License

MIT. This is an independent project, not affiliated with Anthropic.
