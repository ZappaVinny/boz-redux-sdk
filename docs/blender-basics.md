# Blender basics

The editor is built on Blender, a free 3D program. You only need a small part of it to make maps,
and this page is that part. If you know Blender already, skip ahead to
[Your first full map](first-full-map.md): the editor adds **Ctrl+G** (Make prefab) and
**Ctrl+Alt+G** (Ungroup), and changes nothing else.

Keep the mouse over the 3D view (the viewport) when you press keys: Blender sends a key to the area
under the mouse.

## Looking around

| To | Do this |
| --- | --- |
| Turn the view | Hold the **middle mouse button** (press the wheel) and drag |
| Slide the view | **Shift** + middle mouse drag |
| Zoom | Roll the **mouse wheel** |
| Look at the selected object | **View → Frame Selected** (or **.** on the number pad) |
| See the whole map | **View → Frame All** (or **Home**) |

No middle button, or no number pad (a laptop)? In **Edit → Preferences → Input**, tick **Emulate 3
Button Mouse** (then **Alt** + left drag turns the view) and **Emulate Numpad**.

## Selecting

| To | Do this |
| --- | --- |
| Select one object | **Left click** it |
| Add to the selection | **Shift** + left click (click again to drop it) |
| Select several in an area | Left drag over empty space to draw a box |
| Select everything / nothing | **A** / **Alt+A** |

The **outliner** (top right) lists every object by name. Clicking a name there selects it too,
which helps when objects are inside each other. An object's name is its name in the game and in
scripts: double-click it in the outliner (or press **F2** in the viewport) to rename it.

## Moving, turning and sizing

| To | Press, then move the mouse | Click to finish, right click to cancel |
| --- | --- | --- |
| Move | **G** | |
| Turn | **R** | |
| Size | **S** | |

While you move the mouse, you can:

- press **X**, **Y** or **Z** to keep it to one direction (**Z** is up and down);
- type a number to go exactly that far: **G Z 2m Enter** lifts it 2 metres, **R Z 90 Enter** turns
  it a quarter about the vertical axis, **S 2 Enter** doubles its size;
- hold **Ctrl** to snap to the grid.

The sidebar (**N**) shows the selected object's **Location**, **Rotation** and **Scale**, which you
can also type into. Sizes in the editor are in metres.

## Copying, deleting, undoing

| To | Do this |
| --- | --- |
| Copy | **Shift+D**, then move the copy and click |
| Delete | **X** (then confirm) or **Delete** |
| Undo / redo | **Ctrl+Z** / **Ctrl+Shift+Z** |
| Hide while you work / show all again | **H** / **Alt+H** (only in the editor: it doesn't hide it in the game) |
| Save | **Ctrl+S** |

## Edit Mode

**Tab** switches between Object Mode (move whole objects: what you'll do nearly all the time) and
Edit Mode (move the corners and faces of one model). You only need Edit Mode to shape your own
models, or to give a sky to some faces only ([Sky](editor.md#sky)). Press **Tab** again to go back.

## The parts of the window you'll use

- **The viewport:** the map, drawn the way the game draws it.
- **The asset browser** (left, World tab): the game's objects, to drag into the map.
- **The outliner** (top right): every object by name.
- **Properties** (bottom right): the **Game** panel (Object tab) shows what the selected object is
  and its boxes: In the game, Settings, Script and Links.
- **The sidebar** (**N** in the viewport): the **BOZ** tab, the **Problems** panel and more.

The full tour is on [The editor](editor.md). Next: [Your first full map](first-full-map.md).
