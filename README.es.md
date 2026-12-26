# Logitech G502 Family Profile Manager (Linux)

<p align="center">
  <a href="README.md">🇺🇸 English</a> | <a href="README.es.md"><b>🇪🇸 Español</b></a>
</p>

[![CI Pipeline](https://github.com/TheLioN25/g502-profile-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/TheLioN25/g502-profile-manager/actions/workflows/ci.yml)
[![Pruebas Unitarias](https://img.shields.io/badge/tests-425%20pasadas-brightgreen.svg)](tests/)
[![Python](https://img.shields.io/badge/python-%3E%3D3.10-blue.svg)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](pyproject.toml)

> **¿Buscas Logitech G HUB para Linux?** Logitech no ofrece G HUB para Linux. Esta es una alternativa no oficial y de código abierto para la familia G502. Solo el G502 HERO se ha probado en hardware real; el soporte de los demás modelos se basa en las especificaciones de `libratbag`.

Un administrador de perfiles para ratones Logitech G502 en Linux que cambia la configuración del ratón por su cuenta cuando abres un juego.

Configuras los botones, las macros, los niveles de DPI y las zonas de iluminación LED en un editor gráfico, y la aplicación los graba en el ratón mediante [`ratbagctl`](https://github.com/libratbag/libratbag) (`libratbag`). Cuando se inicia un juego o una aplicación, carga el perfil que creaste para él.

<p align="center">
  <img src="docs/images/01_main_window.png?v=1.0.0" alt="Logitech G502 Family Profile Manager - Interfaz GTK4 Neon Armor" width="850" />
</p>

## ¿Cómo instalo el software de Logitech en Linux?

El software oficial no funciona en Linux. Para usar esta alternativa:

1. Instala las [dependencias](#requisitos-del-sistema) (el paquete de Arch las instala por ti) y comprueba que `ratbagctl list` muestra tu ratón.
2. [Instala la aplicación](#instalación).

*Este proyecto no está afiliado a Logitech ni cuenta con su respaldo. Logitech y G HUB son marcas de Logitech.*

## Capturas de pantalla

| Varios perfiles por juego | Opciones y perfil predeterminado |
| :---: | :---: |
| <img src="docs/images/02_multi_profiles.png?v=1.0.0" alt="Soporte Multi-Perfil" width="400" /> | <img src="docs/images/03_profile_options.png?v=1.0.0" alt="Gestión de Perfiles" width="400" /> |
| *Un perfil para cada especialización, rol o personaje.* | *Marca un perfil con ⭐ para que sea el que se carga al abrir el juego.* |
| Selector de acciones y teclas libres | Selector de color de acento (tema Neon Armor) |
| <img src="docs/images/04_action_assignment.png?v=1.0.0" alt="Selector de Acciones y Mapeo de Teclas" width="400" /> | <img src="docs/images/05_energy_accents.png?v=1.0.0" alt="Selector de Acento de Energía Dual" width="400" /> |
| *Elige una acción por categoría (Combate, Habilidades, Macros) o asigna una tecla directamente.* | *Cambia el color de acento entre Carmesí y Cian.* |

## Características

### Interfaz (GTK4 + Libadwaita)

* Un tema oscuro "Neon Armor" con paneles metálicos azul zafiro, bordes luminosos, paneles de acciones en 3D y un brillo suave al pasar el ratón.
* Dos colores de acento, Carmesí y Cian. Tu elección se guarda en disco (`settings.theme_accent`).
* La fuente Plus Jakarta Sans, con la del sistema como alternativa, y títulos alineados con sus iconos.
* Una barra lateral con un divisor que puedes arrastrar (`Gtk.Paned`) para repartir el espacio entre los perfiles configurados y el catálogo de aplicaciones.
* Un icono con borde carmesí, en todas las resoluciones XDG y pixmap.
* Un interruptor de auto-perfil (⚡) en la cabecera que activa y desactiva la detección de juegos. La detección corre en su propio hilo, así que la ventana no se congela, y la cabecera muestra el juego activo y sus DPI.
* Un icono en la bandeja del sistema (StatusNotifierItem) para KDE Plasma y GNOME. Se comunica directamente con el D-Bus de la sesión en lugar de usar `AppIndicator3` de GTK 3. Su tooltip muestra el perfil activo, la aplicación detectada, los DPI, el nivel de batería y si la auto-detección está activa, y al hacer clic trae la ventana principal al frente.
* Un acceso directo `.desktop` con icono SVG que aparece en el menú de inicio de KDE Plasma (Kickoff), en KRunner y en la barra de tareas.
* Un esquema del ratón dibujado con Cairo. Reproduce la forma del ratón y la posición real de los botones, toma el color LED del perfil activo y etiqueta cada botón sin que las líneas se crucen.
* Solo se graban en la memoria del ratón (EEPROM) los ajustes que cambiaron, así que los perfiles cambian casi al instante y el sistema no se traba al cerrar la aplicación.
* Varios perfiles por aplicación: crear, duplicar, renombrar, eliminar y elegir el predeterminado.
* Un selector de acciones agrupadas por categoría (*Combate, Armas, Profesión, Movimiento, Productividad*) y asignación de teclas personalizadas.

### Español e inglés

* La interfaz gráfica, la CLI y la bandeja del sistema están en español y en inglés.
* Puedes cambiar el idioma desde la cabecera en cualquier momento, sin reiniciar.
* En la primera ejecución, la aplicación elige el idioma a partir de `$LC_ALL`, `$LC_MESSAGES` o `$LANG`. El script `scripts/detect-locale.sh` hace lo mismo desde la terminal.
* Los nombres de las aplicaciones de escritorio se muestran en tu idioma según el estándar FreeDesktop / XDG (`Name[es]` frente a `Name` en inglés).

### Modelos G502

* Modelos compatibles: G502 Proteus Core, G502 Proteus Spectrum, G502 HERO, G502 LIGHTSPEED, G502 X y G502 X PLUS / Wireless.
* La aplicación se adapta a cada modelo: el límite del sensor (12.000 o 25.600 DPI), los valores ajustados a ese límite, las zonas de iluminación y el porcentaje de batería de los modelos inalámbricos en la cabecera y en la bandeja.
* El autor solo ha probado el G502 HERO en hardware real. El soporte de los demás modelos se basa en las especificaciones técnicas y simulaciones de `libratbag`. Si notas algo raro en tu modelo, repórtalo en [GitHub Issues](https://github.com/TheLioN25/g502-profile-manager/issues) para ajustarlo.

### Cambio automático de perfil (`engine.py`)

* Un proceso ligero vigila en segundo plano los programas que ejecutas. Lo activas desde la CLI o con el interruptor de la ventana.
* Encuentra juegos y aplicaciones en varios sitios:
  * Steam: juegos instalados (`.acf`) y accesos directos de juegos que no son de Steam (Non-Steam games), que lee de `shortcuts.vdf` con su propio lector del formato binario de Valve (`shortcuts.vdf` -> `steam:<appid>`).
  * Wine, Proton y lanzadores: relaciona el proceso del juego (por ejemplo `Soulframe.x64.exe`) con la entrada del lanzador que lo abrió. Un margen de 3 segundos evita que el perfil cambie de un lado a otro mientras el juego arranca, lo que también ahorra escrituras en la memoria del ratón.
  * Epic Games: a través de Heroic Games Launcher, Legendary y Lutris.
  * El escritorio de Linux: entradas `.desktop` estándar (XDG), buscadas de forma recursiva, incluidos los ejecutables de Windows de las aplicaciones de Wine.
* Al cerrar un juego, detener el motor o apagar el interruptor, vuelve el perfil "Escritorio / Sistema" (`desktop:general`).

### Servicio en segundo plano (`systemd --user`)

* La aplicación funciona como servicio de usuario: arranca al iniciar sesión, se reinicia si falla y la controlas desde la terminal o con el interruptor de la ventana.

### Aislamiento del hardware y anti-trampas

* Como hace G HUB, la aplicación no deja en la memoria del ratón los ajustes de un juego anterior.
* Los botones que un perfil no asigna vuelven a su función de fábrica (*Back, Forward, DPI Shift, Profile Cycle*), así que la configuración de un juego no afecta al escritorio ni a otros juegos.
* Cada botón corresponde a una sola acción. La aplicación nunca genera clics temporizados o repetidos ni pulsaciones automáticas. Aun así, no se garantiza que el sistema anti-trampas de cada juego lo acepte.

### Presets (`presets/`)

* Presets en JSON para Warframe, Soulframe, Guild Wars 2 y AION 2 (con las teclas de profesión F1 a F5 y habilidades personalizables), además de atajos para el escritorio. Puedes añadir los tuyos.

### Pruebas

* 425 pruebas unitarias, todas en `OK` (`python3 -m unittest discover -s tests`). Cubren las reglas del dominio, el guardado atómico en disco, los adaptadores de hardware, el lector binario de VDF, la resolución de lanzadores de Wine, el margen de arranque de los juegos, la lógica de la ventana, la bandeja por D-Bus, los dos idiomas, el acceso directo de escritorio y el servicio systemd.

## Arquitectura del proyecto

El código sigue Domain-Driven Design (DDD) y Clean Architecture: la lógica de negocio, el acceso al hardware y la interfaz están en capas separadas.

[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) contiene los diagramas C4 (contexto, contenedores, componentes), la descripción de cada capa y los registros de decisiones de arquitectura ADR-001 a ADR-008.

```text
g502-profile-manager/
├── docs/                        # Documentación técnica de arquitectura
│   └── ARCHITECTURE.md          # Diagramas C4, Clean Architecture y registros ADR
├── data/                        # Recursos del sistema y accesos directos
│   ├── icons/                   # Iconos vectoriales (sincronizados con la fuente canónica src/gui/icons/)
│   └── io.github.thelion.G502ProfileManager.desktop # Entrada .desktop estándar XDG
├── presets/                     # Presets de desarrollo (sincronizados con la fuente canónica src/services/presets/)
│   ├── desktop_general.json
│   ├── soulframe.json
│   ├── steam_1284210_guildwars2.json
│   ├── steam_230410_warframe.json
│   └── steam_3393110_aion2.json
├── scripts/                     # Scripts de utilidad e instalación en el sistema
│   ├── detect-locale.sh         # Detección regional y configuración de idioma
│   ├── install.sh               # Instalador en un paso para una copia clonada (opción B)
│   ├── install-bin.sh           # Instalación de accesos directos g502 y g502-gui en PATH
│   ├── uninstall-bin.sh         # Desinstalación limpia de binarios en ~/.local/bin
│   ├── install-desktop.sh       # Instalación de lanzador e icono en el sistema
│   ├── uninstall-desktop.sh     # Desinstalación del lanzador XDG
│   ├── install-service.sh       # Instalación y arranque del servicio systemd --user
│   └── uninstall-service.sh     # Detención y desinstalación del servicio systemd
├── src/
│   ├── domain/                  # Entidades de dominio puro (sin dependencias externas)
│   │   ├── application.py       # Entidad Application y Value Object Action
│   │   ├── device.py            # Definición de variantes y capacidades de hardware
│   │   └── profile.py           # Agregado Profile y reglas de asignación
│   ├── services/                # Servicios de aplicación y orquestación
│   │   ├── presets/             # Presets canónicos de juegos (empaquetados en el wheel)
│   │   ├── action_catalog.py    # Gestión de catálogos y presets modulares
│   │   └── profile_manager.py   # Casos de uso de gestión y persistencia de perfiles
│   ├── storage/                 # Capa de infraestructura y almacenamiento
│   │   └── profile_repository.py# Repositorio JSON con recarga dinámica y escritura atómica
│   ├── adapters/                # Adaptadores para sistemas externos y hardware
│   │   ├── ratbag_adapter.py    # Comunicación con libratbag/ratbagctl y aislamiento EEPROM
│   │   ├── application_discovery_adapter.py # Descubrimiento unificado (Steam + Epic + Desktop)
│   │   ├── steam_discovery.py   # Parser de VDF / ACF de Steam
│   │   ├── epic_discovery.py    # Descubrimiento de juegos de Epic Games
│   │   ├── desktop_entries.py   # Parser de archivos .desktop con soporte XDG multilingüe
│   │   └── process_discovery.py # Inspección de procesos del sistema
│   ├── gui/                     # Capa de presentación GTK4 / Libadwaita
│   │   ├── icons/               # Iconos canónicos de la aplicación (empaquetados en wheel)
│   │   ├── app.py               # Punto de entrada de la aplicación gráfica
│   │   ├── window.py            # Ventana principal y control de eventos
│   │   ├── lighting_panel.py    # Panel modular de iluminación RGB LIGHTSYNC
│   │   ├── performance_panel.py # Panel modular de sensibilidad DPI y sensor
│   │   ├── tray.py              # Indicador en bandeja del sistema (D-Bus StatusNotifierItem)
│   │   ├── dialogs.py           # Diálogos modales (ActionPicker, NewProfile)
│   │   ├── mouse_diagram.py     # Canvas vectorial interactivo en Cairo
│   │   └── style.css            # Estilos Adwaita personalizados
│   ├── i18n.py                  # Motor singleton de internacionalización y traducciones
│   ├── engine.py                # Demonio de automatización en tiempo real
│   └── cli.py                   # Herramienta de línea de comandos
└── tests/                       # Suite de pruebas unitarias automatizadas
```

## Dónde mirar al revisar el código

| Área | Archivo o componente | Qué revisar |
| :--- | :--- | :--- |
| Arquitectura y C4 | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Diagramas C4 en Mermaid (contexto, contenedores, componentes) y los límites de Clean Architecture. |
| Decisiones de diseño (ADR) | [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md#5-architecture-decision-records-adr) | Ocho ADR: mapeo 1:1 por las reglas anti-trampas, bandeja por D-Bus sin GTK3, guardado atómico, varios modelos G502, i18n, systemd y otros. |
| Capa de dominio (DDD) | [`src/domain/`](src/domain/) | Entidades y Value Objects sin librerías externas (`Profile`, `Button`, `Action`, `DpiConfiguration`). |
| Traducciones (i18n) | [`src/i18n.py`](src/i18n.py) | El singleton `I18nManager` con su catálogo aparte, guardado atómico en `~/.config/g502-preferences.json` y detección del idioma. |
| Guardado atómico | [`src/storage/profile_repository.py`](src/storage/profile_repository.py) | Patrón Repositorio con escritura atómica en dos pasos (`NamedTemporaryFile` + `replace`) y recarga por `mtime` cuando otro proceso cambia el archivo. |
| Aislamiento del hardware | [`src/adapters/ratbag_adapter.py`](src/adapters/ratbag_adapter.py) | Limpieza de ajustes sobrantes en la memoria del ratón y vuelta a los valores de fábrica, como hace G HUB. |
| Bandeja del sistema por D-Bus | [`src/gui/tray.py`](src/gui/tray.py) | StatusNotifierItem directo sobre `Gio.DBusConnection`, que evita el conflicto de `AppIndicator3` con GTK4. |
| Concurrencia en la ventana | [`src/gui/window.py`](src/gui/window.py) | Vigilancia en un hilo aparte (`threading.Thread`) y actualizaciones de la interfaz enviadas de forma segura con `GLib.idle_add`. |
| Pruebas unitarias | [`tests/`](tests/) | Pruebas con dobles de prueba (`python3 -m unittest discover -s tests`). |
| CI/CD | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) | Pruebas con una pantalla virtual (`xvfb-run`), comprobación de que el wheel incluye sus recursos y construcción PEP 517 en `ubuntu-latest`. |

## Instalación

### Opción A: Arch Linux, Manjaro, CachyOS o EndeavourOS (paquete nativo)
Descarga el archivo `.pkg.tar.zst` de la [última versión publicada](https://github.com/TheLioN25/g502-profile-manager/releases/latest) e instálalo. `pacman` instala también las dependencias:
```bash
sudo pacman -U ~/Descargas/g502-profile-manager-*-any.pkg.tar.zst
```
Comprueba que el sistema ve tu ratón:
```bash
ratbagctl list
```
Si quieres que el perfil cambie solo en segundo plano, activa el servicio:
```bash
systemctl --user enable --now g502-profile-manager.service
```
El paquete instala los comandos `g502` y `g502-gui`, el acceso directo del menú con su icono, los presets y el servicio de usuario de `systemd`. No se actualiza solo: para actualizar, instala de la misma forma el archivo de la versión más reciente.

Si antes instalaste con la opción B, quita primero el comando, el acceso directo y el servicio de esa copia, porque tienen prioridad sobre el paquete. Desde la carpeta clonada, ejecuta `python3 src/cli.py uninstall-service`, `python3 src/cli.py uninstall-desktop` y `python3 src/cli.py uninstall-bin`. Tus perfiles no se tocan.

Si prefieres construir el paquete tú mismo (aún no está en el AUR):
```bash
git clone https://github.com/TheLioN25/g502-profile-manager.git
cd g502-profile-manager/packaging/aur
makepkg -si
```

### Opción B: cualquier distribución Linux
Primero instala las [dependencias](#requisitos-del-sistema) de tu distribución. Después:
```bash
git clone https://github.com/TheLioN25/g502-profile-manager.git
cd g502-profile-manager
./scripts/install.sh
```
El instalador comprueba que estén las dependencias, instala los comandos `g502` y `g502-gui` en `~/.local/bin` y el acceso directo del menú, te pregunta si quieres el servicio en segundo plano y comprueba que `ratbagctl` ve tu ratón. No instala paquetes del sistema: si falta alguno, te dice cuál instalar. Los scripts por separado (`install-bin.sh`, `install-desktop.sh` e `install-service.sh`) siguen funcionando.

## Requisitos del sistema

1. Linux con Python 3.10 o superior.
2. libratbag y `ratbagctl`, el servicio que configura ratones para juegos en Linux.
3. GTK4, Libadwaita y PyGObject para la interfaz.

### Instalación de dependencias

* Debian, Ubuntu, Pop!_OS:
  ```bash
  sudo apt install libratbag-tools ratbagd python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 python3-cairo
  ```

* Arch Linux, Manjaro, CachyOS:
  ```bash
  sudo pacman -S libratbag python-gobject gtk4 libadwaita python-cairo
  ```

* Fedora:
  ```bash
  sudo dnf install libratbag-ratbagd python3-gobject gtk4 libadwaita python3-cairo
  ```

### Comprobar el servicio del ratón
Comprueba que el sistema ve tu G502:
```bash
ratbagctl list
```
`ratbagd`, el servicio que usa `ratbagctl`, arranca solo cuando algo lo llama. Si tu ratón no aparece, arráncalo a mano y vuelve a probar:
```bash
sudo systemctl enable --now ratbagd
```

## Uso

### 1. Interfaz gráfica (recomendada)
Abre la ventana desde el menú de aplicaciones, o con:
```bash
g502-gui
```
En una copia clonada sin los comandos instalados, usa `python3 src/gui/app.py`.
* Cambia entre español e inglés en cualquier momento desde el icono de idioma de la cabecera.
* Las aplicaciones ya configuradas aparecen arriba. Para configurar un título nuevo, búscalo en el catálogo de abajo.
* El interruptor ⚡ de la barra superior activa la vigilancia en segundo plano: al entrar o salir de un juego, aplica o restaura su perfil sin congelar la ventana.
* Ajusta los DPI y el color LED, o haz clic en un botón del esquema para asignarle una acción del catálogo o una tecla personalizada.
* "Aplicar al ratón" graba la configuración en la memoria del ratón al momento.

### 2. Acceso en el menú de aplicaciones (KDE Plasma, GNOME)
Para añadir la aplicación y su icono SVG al menú de inicio (Kickoff, KRunner, barra de tareas):
```bash
# Instalar acceso directo en ~/.local/share/applications/ e icono en ~/.local/share/icons/
./scripts/install-desktop.sh

# Para desinstalar el acceso directo:
./scripts/uninstall-desktop.sh
```

### 3. Servicio en segundo plano (`systemd --user`)
Para que la detección automática arranque sola cada vez que inicias sesión:
```bash
# Instalar y arrancar el servicio de usuario systemd
./scripts/install-service.sh

# Consultar el estado del servicio:
g502 service-status

# Inspeccionar logs en vivo con journalctl:
journalctl --user -u g502-profile-manager.service -f

# Detener y desinstalar el servicio:
./scripts/uninstall-service.sh
```

### 4. Motor de detección desde la terminal
También puedes ejecutar la detección automática directamente desde una terminal o un script:
```bash
python3 src/engine.py
```

### 5. Línea de comandos (CLI)
Ejecuta la CLI con `python3 src/cli.py`, o instala los comandos `g502` y `g502-gui` en `~/.local/bin`:
```bash
# Ejecutar comandos directamente:
g502 list                       # Listar aplicaciones detectadas
g502 profiles                   # Listar perfiles configurados
g502 status                     # Diagnóstico de hardware, variantes y batería
g502 export respaldo.json       # Exportar perfiles
g502 --lang en status           # Ejecutar CLI en inglés
g502-gui                        # Abrir la interfaz gráfica
```

### 6. Copias de seguridad y perfiles compartidos (`export` / `import`)
Para pasar tus perfiles a otro equipo o guardar una copia:
```bash
# Exportar todos los perfiles configurados a un archivo JSON:
g502 export mi_respaldo.json

# Exportar únicamente los perfiles de un juego específico:
g502 export warframe_perfiles.json --app steam:230410

# Importar perfiles desde un archivo (omite duplicados de forma segura):
g502 import mi_respaldo.json

# Importar sobrescribiendo perfiles existentes con el mismo ID:
g502 import mi_respaldo.json --overwrite
```

## Compatibilidad con juegos (Steam, Proton, Wayland)

Si juegas títulos de Windows mediante Steam Play / Proton:
* Usa una versión estable, como Proton 10 o Proton Experimental.
* Si juegas bajo Wayland (por ejemplo en KDE Plasma o GNOME) con versiones personalizadas de Wine o Proton y las teclas asignadas al ratón no funcionan en el juego, añade este parámetro en las opciones de lanzamiento del juego en Steam:
  ```bash
  PROTON_ENABLE_WAYLAND=0 %command%
  ```
  Con MangoHud, usa `PROTON_ENABLE_WAYLAND=0 mangohud %command%`. Así el juego funciona a través de XWayland, donde las pulsaciones llegan sin problemas.

## Pruebas

Para ejecutar las 425 pruebas unitarias:
```bash
python3 -m unittest discover -s tests -v
```
La ejecución termina con `OK`. Las pruebas comprueban las reglas del dominio, el guardado atómico en disco, la importación y exportación de perfiles, los comandos al hardware (con dobles de prueba), el lector binario de VDF, la resolución de procesos, el margen de arranque de los juegos, los idiomas y la lógica de la ventana. No necesitas tener el ratón conectado para ejecutarlas.

## Licencia

Licencia MIT. Consulta [LICENSE](LICENSE) o [pyproject.toml](pyproject.toml).
