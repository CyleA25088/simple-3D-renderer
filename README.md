# Simple 3D Renderer

A lightweight, zero-dependency 3D model viewer written in Python using only the standard library. Renders 3D shapes and model files with Phong shading, a soft contact shadow, a fading floor grid, and an orbit camera — all drawn directly onto a tkinter canvas.

## Instructions for Build and Use

Steps to run the software:

1. Make sure Python 3.8 or later is installed (tkinter is included with standard Python on Windows and macOS).
2. No additional packages are required — the renderer uses only Python's standard library.
3. Run the viewer: `python main.py` — or pass a model file directly: `python main.py path/to/model.stl`

Instructions for using the software:

1. Use the **Shape** dropdown to pick one of the 8 built-in shapes (cube, sphere, torus, cylinder, cone, pyramid, icosahedron, torus knot), or press keys **1–8**.
2. Click **Open model...** (or press **O**) to load a `.obj` or `.stl` file from disk. A sample STL file (`REXBURG_TEMPLE_TheisEdit.stl`) is included.
3. Interact with the view using the mouse and keyboard (see Controls below).

### Controls

| Input | Action |
|---|---|
| Left-drag | Orbit around the model |
| Scroll wheel | Zoom in / out |
| Arrow keys | Orbit |
| `+` / `-` | Zoom |
| `1`–`8` | Switch to built-in shape |
| `W` | Cycle render mode (Shaded → Shaded + edges → Wireframe) |
| `Space` | Toggle auto-rotate |
| `G` | Toggle floor grid and shadow |
| `B` | Toggle back-face culling |
| `C` | Pick object color |
| `O` | Open a model file |
| `R` | Reset the camera |
| `H` | Show help dialog |

## Development Environment

To recreate the development environment, you need the following:

* Python 3.8 or later — https://www.python.org/downloads/
* tkinter — included with the standard CPython installer on Windows and macOS; on Linux install with `sudo apt install python3-tk` (Debian/Ubuntu) or the equivalent for your distro
* No third-party packages are required

## Useful Websites to Learn More

I found these websites useful in developing this software:

* [Phong Reflection Model – Wikipedia](https://en.wikipedia.org/wiki/Phong_reflection_model)
* [Wavefront .obj file format – Wikipedia](https://en.wikipedia.org/wiki/Wavefront_.obj_file)
* [STL file format – Wikipedia](https://en.wikipedia.org/wiki/STL_(file_format))
* [tkinter Canvas documentation – Python docs](https://docs.python.org/3/library/tkinter.html)
* [Newell's method for polygon normals](https://www.khronos.org/opengl/wiki/Calculating_a_Surface_Normal)

## Future Work

The following items I plan to fix, improve, and/or add to this project in the future:

* [ ] Add smooth (per-vertex) shading by averaging face normals at shared vertices
* [ ] Support texture-mapped rendering for `.obj` files with `.mtl` materials
* [ ] Add an export button to save the current view as a PNG image
* [ ] Improve performance for high-polygon models (e.g. vertex buffer caching, culling optimizations)
* [ ] Support dragging and dropping model files onto the window
