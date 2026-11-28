# Blender DualSense Studio

[Русский](../README.md) · **English**

Fly a camera through a Blender scene with a PlayStation DualSense, record a take, then pick the frames you want in a local web editor. The exported MP4 gives a video generator a reference for camera movement, framing and timing.

**Take 14.** The top half shows the Blender animatic. The bottom half shows the video generated from it. Both start on the same beat, so you can follow the aircraft through the same camera move.

[![Take 14. A jet flying over a forest, with the Blender animatic above the generated footage](media/v014-comparison.webp)](https://github.com/tkuzyuminskaya1988-hue/blender-dualsense-studio/releases/download/v1.0.0/v014-vertical-comparison.mp4)

[Download the comparison with sound · MP4 · 1080 × 1920 · 15 seconds](https://github.com/tkuzyuminskaya1988-hue/blender-dualsense-studio/releases/download/v1.0.0/v014-vertical-comparison.mp4)

The included scene gives you a full minute to film a jet flying roughly 9 km over a forest at 540 km/h. The camera can follow the aircraft while you adjust altitude, distance and angle. Take 14 is a 14.75-second recording from that scene (354 frames at 24 fps). [Watch the original animatic](../renders/v014/preview.mp4)

## What you need

| Component | Tested setup |
| --- | --- |
| Mac | Apple Silicon. The bundled controller library is built for arm64. |
| Blender | Version 5.3.0 in `/Applications/Blender.app`. The application path is set in `blender_mcp.py`. |
| Python | `/usr/bin/python3`. The web server and MCP bridge use the Python standard library. |
| FFmpeg | A build with `libx264`, available on the launcher's `PATH` or at `~/.local/bin/ffmpeg`. The latter also works when launching from Finder. |
| Controller | A PlayStation DualSense connected to macOS over USB or Bluetooth. A mouse and keyboard are enough to review and export an existing take. |

## Record your first take

The interface is in Russian. The steps below include the labels you'll see on screen.

1. Clone the repository or choose **Code → Download ZIP** on GitHub. If you downloaded the ZIP, extract it to a folder where you can save your takes.
2. Double-click **Открыть монтажную.command** (Open web editor). You can also run the following command from the project root. The launcher prints a local address and opens the editor in your browser. Keep the Terminal window open while filming.

   ```sh
   /usr/bin/python3 -B launch.py
   ```

3. Select **Версия 014** (Version 014), move the playhead to a frame, then click **Камера в Blender ↗** (Open camera in Blender). This opens a working copy at that frame and loads the camera controls in the **Полёт** (Flight) panel.
4. With the Blender window active, look for **DualSense подключён** (DualSense connected). Press **△** to return to the starting position. Press **□** to record, fly for a few seconds, then press **□** again to stop. Want another try? Press **△** to discard the attempt, line up the shot, and press **□** when you're ready.
5. Click **Сохранить дубль в монтажную** (Save take to editor). Blender renders only the recorded frames. The panel shows the render percentage, then the MP4 encoding stage. When it says **Готово** (Done), select the new version above the web player. Your first take in a fresh copy will be **015**.

## Camera controls

| Control | Action |
| --- | --- |
| Left stick | Move forward, backward or sideways. Push farther to move faster. |
| Right stick | Pan and tilt. |
| R2 / L2 | Rise / descend. Trigger pressure controls speed. |
| L1 | Hold for fine control over movement and rotation. |
| × (Cross) | Set a keyframe for the current camera position and rotation. |
| □ (Square) | Start or stop recording a segment. |
| △ (Triangle) | Discard the current attempt and restore the selected version's camera at frame one. Press Square when you want to record again. |

In the Flight panel you can adjust base speed, turn rate, stick dead zone, response curve and the last frame to record. Full left-stick or trigger travel gives you three times the base speed. For free flight, uncheck **Следовать за самолётом** (Follow aircraft).

## Review, leave notes and export

- Press **Space** to play or pause. Use **← / →** to step one frame at a time, or enter a timecode in `MM:SS:FF` format.
- Press **I** and **O** to set the first and last frames of your clip. Both are included. Click **Смотреть отрезок** (Preview selection), then **Вырезать MP4** (Export MP4). The editor saves the file in `clips/` and displays a download link.
- To leave a note, select a frame, type your comment, choose a category and click **В список** (Add to list). Click **Сохранить пакет** (Save batch) to write the notes to `notes.json`. Each entry includes the version, timecode and source frame in Blender so an AI assistant can find the shot.
- You can publish multiple recorded segments as one version. The editor maps each preview frame back to the scene, so you can reopen the camera at the right moment even after cutting a minute-long flight down to a few seconds.

## Start a new project with an AI assistant

Give the assistant the project ZIP or open a chat in the cloned repository. For example:

> Read AGENTS.md, launch the web editor and open the camera in Blender. I want to film a flight over a frozen river. Keep the DualSense controls, use Triangle to reset the take, and publish only the frames I record.

The project guide describes the scene, the animation channels the camera rig needs, and how to replace the aircraft or landscape. When generating a video, use the exported animatic for motion and framing. Separate reference images can supply the subject's appearance and the look of the environment. [Project guide for AI assistants (Russian)](../AGENTS.md)

## MCP and command-line access

The web editor starts the local Model Context Protocol (MCP) bridge when needed. To connect an external MCP client, use the **stdio** transport with `/usr/bin/python3` as the command. Pass `-B` and the absolute path to `blender_mcp.py` as separate arguments. You can also run these commands from the project root:

```sh
/usr/bin/python3 -B blender_mcp.py list_versions '{}'
/usr/bin/python3 -B blender_mcp.py read_notes '{}'
/usr/bin/python3 -B blender_mcp.py open_camera '{"version":"v014","frame":1}'
```

The `frame` argument to `open_camera` is a position in the selected preview, starting at 1. The bridge maps it to the source frame in Blender. The `publish_take` tool accepts the ID of a snapshot in `takes/`. During filming, the save button in Blender handles publication.

## Project files

| Path | Contents |
| --- | --- |
| `flight.py`, `native/` | Blender camera controls, keyframe recording, take reset, render progress, the controller library and its Objective-C source. |
| `launch.py`, `server.py`, `web/` | Launcher, local HTTP server, video player, clip selection and frame notes. |
| `blender_mcp.py` | Opens working copies, maps frames, renders in the background and publishes versions. |
| `tools/` | Scene builder, procedural forest and frame recovery for older takes. |
| `renders/v014/` | Blender scene, preview video, frame map and thumbnail for Take 14. |
| `takes/`, `renders/vNNN/`, `clips/` | Working copies and snapshots, published versions and exported clips, respectively. |
| `notes.json` | Saved frame notes. The browser stores draft notes and clip markers. |

## Troubleshooting

- **macOS sees the controller, but the camera stays still.** Bring Blender to the foreground, stop normal timeline playback and check the controller indicator in the Flight panel.
- **The scene opens without the Flight panel.** Open it from the web editor using **Камера в Blender ↗**. If startup fails, check the Blender application path and `takes/<working-copy-id>/blender.log`.
- **Publishing a take fails.** Check `render.log` in the latest snapshot folder under `takes/`. If the frames rendered successfully, check whether Blender can find FFmpeg to encode the MP4.
- **The player still shows the previous take.** Return to the editor tab and select the new version above the player. The version list refreshes about every four seconds and keeps your current playhead position.
