# After Hours Arcade · Blackout Trial

**University project by Hasan Mohamed Othman** · Student ID **231004058**

After Hours is a first-person 3D arcade for macOS and Windows. **Original** lets you explore the arcade and play AI Pac-Man, Tron, Battleship, and Connect 4. **Security** turns the arcade into a night shift. Keep the business running, identify impostors, and restore power when the breakers trip.

## Gameplay

| Security sidearm | Restoring power |
| --- | --- |
| [![A guard fires at a revealed anomaly, reloads, and stops it.](media/shooting.gif)](media/shooting.mp4) | [![The guard traces a circuit, balances relay loads, and routes a signal to turn the arcade lights back on.](media/restoring-power.gif)](media/restoring-power.mp4) |
| An anomaly reveals itself on the arcade floor. The guard reloads between shots. | Three breaker puzzles bring the lights back on and reopen the arcade. |

| AI Pac-Man cabinet | Online multiplayer |
| --- | --- |
| [![The player walks up to the AI Pac-Man cabinet and plays a round with the AI search overlay visible.](media/arcade-cabinet.gif)](media/arcade-cabinet.mp4) | [![A second named guard moves around the same online Security room.](media/multiplayer.gif)](media/multiplayer.mp4) |
| Step up to a cabinet, start a game, and watch the ghost search paths. | Two guards share a live Security room on the VPS. |

Select any GIF to open its full-resolution MP4.

## Run from source

Use Python 3.11 or newer on macOS or Windows. From the repository folder, run the commands for your platform.

**macOS**

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python Trial.py
```

**Windows (PowerShell)**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe Trial.py
```

Choose **Original → Offline** for the arcade or **Security → Offline** for the night shift. For Security, earn 10 coins in each of three shifts. When the power goes out, talk to Mara for a flashlight and repair the three breakers in the service room.

| Control | Action |
| --- | --- |
| **WASD**, mouse | Move and look |
| **Shift** | Run |
| **E** | Interact with a cabinet, table, character, or breaker |
| **1**, **2**, **3** | Equip the broom, sidearm, or flashlight in Security |
| **Click**, **R** | Use the equipped tool or reload the sidearm |
| **Esc**, **F11** | Close a puzzle or pause, or toggle fullscreen |

## Multiplayer hosting

The online multiplayer server runs on a remote Linux **virtual private server (VPS)**. Both players' games connect to that VPS over an encrypted SSH connection. The laptop that selects **Host Match** asks the VPS to create a room and issue a six-character code. The second player enters that code under **Join Match**. The VPS runs the shared match and sends updates to both players while each desktop app draws its own 3D view.

**Security Online** supports two guards working on the same shift. **Original Online** supports up to three players in an arcade room, with two players per multiplayer game.

The public source runs offline out of the box. Online play requires a server profile issued by the server operator. VPS access keys and game tokens are distributed privately.

## Credits

The cabinet and table games build on the team's AI Arcade project. Quaternius created the [CC0 player models and animations](characters/CREDITS.md) and the [CC0 rat](https://poly.pizza/m/iltq5bVNaV).

The anomaly uses DannyAg’s [Wendigo model](https://sketchfab.com/3d-models/28dea1b1f0eb4e348ab8a8afeae1b5ab) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), with sampled vertex colors and custom movement and attack animations. The service-room metal is adapted from [ambientCG PaintedMetal015](https://ambientcg.com/view?id=PaintedMetal015) (CC0).

Audio includes assets adapted from [faxcorp’s Electricity Game Sound Pack](https://opengameart.org/content/electricity-game-sound-pack), [EZduzziteh’s Hurt Sound Effects](https://opengameart.org/content/hurt-sound-effects), and [Tabasco’s Gunshot Sounds](https://opengameart.org/content/gunshot-sounds) (CC0). Mara’s dialogue uses the macOS Samantha voice.
