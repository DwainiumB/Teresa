# Teresa desktop

Double-click `Teresa.exe`. Keep it together with the other files it came with. It runs on 64-bit Windows 10 or 11 and does not need Python.

## First start

The app asks for your own copy of Mario Kart Wii. You do this once. Choose one, or drop it on the window:

- **A disc image** (ISO, WBFS, RVZ, WIA, GCZ or CISO). Only the race files are copied into the `game` folder here, about 200 MB. This needs [Dolphin](https://dolphin-emu.org) on the computer. If the app cannot find it, it asks for your `Dolphin.exe`.
- **An extracted game folder**, one with `Race\Common.szs` in it. The files are used where they are.

**File > Game files** changes this later. `teresa-search game DISC_IMAGE_OR_FOLDER` does the same from the command line.

## A search in four steps

1. **Load a ghost.** Drop a three-lap `.rkg` driven with manual drift anywhere on the window, or press Open ghost. Several files or a folder give a list to choose from.
2. **Choose what to improve** in the Search list:
   - **Ending** searches the last frames before the finish (130 by default). A new search starts after each one ends, until you press Stop or the time limit is reached. Start here with a very fast ghost.
   - **Section** searches between two frames until you stop it, and saves each better attempt.
   - **Section + carry** searches between two frames, then tries to carry the lead to the finish. It ends by itself.
   - **Walk back** starts at the ending and works back to a frame. It ends by itself.
   - **Fastest lap** searches the last frames of one lap, scored on that lap's time instead of the race time (a flap). It repeats like Ending. The ghost does not have to finish the race: one that stops after the lap counts opens in this goal by itself.
   - **Whole race** makes small fixes along the whole race with the Adaptive, Auto, Beam, Refine or Recovery method. Best for normal player ghosts.
3. **Press Start.** Pause freezes the search and its clock. Stop keeps everything found so far. So does closing the window.
4. **Export.** Select a line in the list and press Export selected, or double-click the line.

## The race timeline

It shows speed, laps, landings and item uses. Frames are counted from the first input in the ghost file, the start of the countdown: GO is frame 240. Up to version 0.4.0 the camera pan was counted too: take 173 off older frame numbers. Move the mouse over it to read a frame. The grey strip below the speed line is steady ground, the best place to end a section. The blue area is the part to be searched:

- Section and Section + carry: drag from start to end. Drag to the right edge (or type the finish frame) to search up to the finish; that repeats like Ending.
- Ending, Walk back and Fastest lap: click where the search should begin.

You can also type the frames.

Turn the mouse wheel over it to zoom in, which makes single frames easier to hit. Move along with the bar below it, Shift and the wheel, or by dragging with the right button.

**Track in 3D**, the box under the graph, shows where on the track that part is, beside the results. It is off at first, and your choice is remembered.

## Section attempts

A lead in the middle of the race is not a faster finish yet. Section saves each better attempt as a ghost anyway, so you can watch it: its inputs up to the end of the section, then those of your ghost. They are in the table as "Section to" a frame, with the lead there, and in the run folder as `section-1987-ahead-1.202ms.rkg`. "No finish" means that the old inputs do not work out after it. Such a ghost shows the time of your old one.

To improve one section after another:

1. Load your ghost and search the first section. Press Stop when it is good enough.
2. **Go on from**, beside the ghost's name, now shows the last attempt. Click another line of the results to go on from that one instead.
3. Choose the next section, beginning at or soon after the end of the last one, and press Start.

Each new attempt holds all the sections before it. The ghost you loaded stays loaded, and every lead is measured against it. Choose "The loaded ghost" to begin with its own inputs again. The list is emptied when you load another ghost.

You can also load a ghost that does not finish. Section can search any part of it, up to where its inputs end.

**More settings** has two limits for where the section ends: **Max distance off line** and **Max angle off**. Up to there a difference costs nothing, and anything beyond does not count. Tight limits keep leads that are easier to carry on. Left empty, there is no fixed limit, but every bit away from the line costs a little time.

An attempt only counts if it is on the same lap as your ghost where the section ends, with the same key checkpoints. With an ultra shortcut, end the section just after the kart has reached the checkpoint: Teresa cannot tell whether an attempt will still reach one that comes later.

## Watch search

This is still a test, so it is hidden at first. Turn on **View > Watch search (test)** to get the **Watch search** button under the graph.

The button opens a window with the real track and kart. It replays the best attempts of the running search, updated about once a second: the best one in green, the loaded ghost in red, up to five others faintly. Before a search it shows the loaded ghost. It works for Ending, both kinds of Section, Walk back and Fastest lap, not yet for Whole race. Moving objects such as cars and Thwomps are not shown. If your browser draws without the graphics chip, the picture is coarser and less smooth, so that the search keeps most of its speed.

The models are made from your own game files the first time a track or kart is shown, and kept in the `models` folder here. They belong to Nintendo, so do not share that folder. If there is no kart model, an arrow is shown instead. The kart files are looked for in the game folder and the disc image given under **File > Game files**; **File > Kart models** picks another extracted game folder.

The window is a page that Teresa shows to this computer only, in Microsoft Edge or your default browser. It needs no internet.

## Fastest lap

**Lap** picks the lap; Fastest takes the ghost's quickest one. The time is worked out like in the game: both ends of the lap are rounded up to a millisecond. Beginning before the start of the lap is allowed, and then an earlier or later start counts too.

Only the lap is scored. Whatever comes after it is played with the ghost's old inputs, so a ghost that finished the race may not finish any more. Drive the rest again once the lap is done.

## Settings

The time limit is in minutes; `90s`, `10m` and `2h` also work, and 0 means no limit. Pauses do not count. **More settings** holds the rest. Rest the mouse on any setting for an explanation.

**View** switches between Light and Dark. Match Windows, the default, uses whichever Windows is set to. The choice is remembered.

## Continuing

When a search ends or you stop it, **Open folder** appears under the results and opens the folder of that run.

**File > Saved runs** lists earlier runs from the app, newest first. You can also drop a run folder on the window. **Continue run** goes on with the run on screen, with new random numbers. As soon as you change a setting other than the time limit, the button says **Start** and makes a new run with the same ghost.

**New run from best** loads the best ghost of this run as a new starting point, so you can improve another part of the race.

The best ghost is also in the run folder, named after its track and vehicle: `MH-Flame-Runner-best.rkg`. **Export selected** suggests a name with the time: `MH-Flame-Runner-1m40s853.rkg`.

## Legal inputs only

The game sets the hop/drift input itself, and only while A and B (or R) are both held. Every search follows that rule, and so does every saved ghost. When you load a ghost that breaks it, Teresa looks for legal inputs that give exactly the same run: A and B held with the drift, or no drift. If that works, it tells you and uses a repaired copy from `runs\repaired`. Your own file stays as it is. If the run needs its illegal inputs, the ghost cannot be used, and Teresa names the frames. Every stick direction is allowed: the Wii Wheel reaches them all, but the GameCube controller cannot reach the outer corners.

## Simplify inputs

Searches leave many inputs that do nothing, which makes a ghost hard to read and to work on by hand. **Simplify inputs** takes them out and asks where to save the new ghost. It uses the selected line, or the loaded ghost before a search. It tries to remove:

- D-pad presses.
- Up and down on the stick while on the ground.
- Letting go of A.
- Stick values in a hop other than full left, full right or neutral.
- Letting go of B in a hop. B is then held until the hop ends.
- Braking (B without a drift), with or without A. It becomes just A.

Braking is only changed where the buttons then switch less often.

Every change is replayed, and kept only if the kart does exactly the same on every frame up to the finish. The stick still turns the kart a little in the air, so many stick values in hops have to stay as they are. It usually takes a few seconds. The time does not change.

Both this and the repair compare runs in Kinoko only. Play the ghost in Dolphin before you share it.

## Reading the results

- The numbers are in the status bar. Best shows how much is missing to the next whole millisecond, also before a search starts. That can be up to 1.68 ms, because the game rounds the start of every frame down and some milliseconds on its clock last longer than others.
- While one of the deep searches runs, the progress bar shows how far the current search is. "Tries count" is the share of runs that finish the section properly.
- A best score at a frame is a lead in the middle of the race. It is not a faster finish yet.
- Every listed ghost was replayed in Kinoko to its time. That does not check it in Dolphin.

Runs are saved in the `runs` folder beside the app.
