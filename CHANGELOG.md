# Changes

Nemo's revisions are a letter and a number: B.1, B.2 and so on. When the number reaches
127 the letter moves on (B.127, then C.1). Each commit message starts with its revision.

## 0.3.0 (revision B.28), 7 December 2026

### New

- **The Anime Studio.** An anime short from a story, made from a plan you read and approve
  first (`anime.yml`: style, cast, places, shots). Each place is painted once and every shot
  there is painted from it; each character is painted alone, cut out and placed, so people
  are no longer jumbled into the scenery. Lines are spoken first and set each shot's length,
  the music sits 12 dB under every line, and subtitles are written beside the film. Unchanged
  work is never made again; `--retake` and `--take` try another picture or go back to one.
  The method follows makevoid's Make an Anime (MIT), rebuilt with Nemo's own tools, none of
  its code and none of its paid cloud calls. `nemo anime`.
- **A voice for each character.** Every anime character is given one of Kokoro's English
  voices by whether the story calls them he or she, never the narrator's. A voice Nemo had
  to guess is marked in the plan for you to change.
- **Nemo's own voice.** Nemo now speaks with two offline voices that ship with it (Kitten
  for what it says live, Kokoro's George for narration), instead of the system's voice.
- **Better hearing.** On machines where Whisper does not run, Nemo listens with Parakeet
  TDT 110M instead of Vosk, primed with the words in your parts library. Part numbers and
  units said aloud ("R C five two two", "two hundred milliamps") are written the way the
  library writes them. In a trial of 40 spoken requests it heard 90 of 92 key terms, against
  42 for Vosk.
- **Music Room: the Composer** writes new songs on your own computer with ACE-Step 1.5
  (built by Nemo, run on the CPU) and keeps the seeds so `nemo music again` can remake one.
  `nemo music compose`, or ask "write me a song about ...".
- **Game Studio: painted art.** Godot games get painted, cut-out and checked sprites for the
  player, the collectible and the goal, a backdrop from the idea's setting, a tiling ground,
  and jump, collect, goal and fall sounds made by code. A sprite that fails its check falls
  back to a shape, and Nemo says so.
- **Audio: 17 sound effects made by code.**
- **Workshop: the Fitter** checks every part against the enclosure as printed (SolidCraft,
  MIT or Apache-2.0). A part that cuts into a wall, a rim or another part stops the step, with
  its name, how much and where.
- **Computer Lab: the Foreman** queues firmware tests and ship checks, and the Timekeeper
  times them.
- **Design mode keeps the model's working memory at half size** (q8_0), about 270 MB less in
  all, and passed more of Nemo's own design tests, not fewer. On NVIDIA graphics, a newer
  llama.cpp reads prompts 69 % faster.
- **NemoIso:** the image is built from a committed revision only, by script, and the stick
  writer checks the stick's file system, the room and FAT32's 4 GiB limit first, then reads
  every file back by sha256.

### Fixed

- Story to film and anime: the narrator reads each scene in order, quotes go to the person
  who says them (including "she said" and a quote that carries on after its tag), and a
  character introduced as "her brother Tom" or "Her name was Agnes" is cast as he or she.
- Film and anime scenes are painted without a signature.
- Library: a chapter no longer runs on into the next one; titles and sentence starts get
  their capitals.
- A request for a software app is answered plainly instead of being passed between
  departments.
- Talking to Nemo with no model loaded now loads the talk model instead of showing an error.
- Layout: the window stays maximised after Home, an empty reply area is hidden, projects
  that share a name show their folder, long names scroll, and the Print Shop lists split
  pieces under their model.
- Image builds take one compile job per 2 GB of free memory, and the image fits a FAT32
  stick again.

### Known limits

- The new hearing and voices have been tried on an emulated processor without AVX, not yet
  on the 2011 test laptop or with a real microphone.
- The Composer is slow on old processors: a 30-second song took 91 seconds on a modern CPU.

## 0.2.0 (revision B.7), 19 November 2026

### New

- **Music Room: mixing and mastering.** The Mix Engineer mixes a song's stems (one file per
  instrument or voice) in SoundCraft. Code brings every stem to the same level as a starting
  point, moves any stem you name ("vocals=+3", "guitar=-2,left"), bounces the mix, and keeps
  the SoundCraft session so you can carry on by hand. The Mastering Engineer makes a finished
  mix sound like a reference song you choose (Matchering). Nemo never fetches a reference.
  `nemo music mix`, `nemo music master`.
- **Film Studio: hand editing and animation.** The Finishing Editor turns a finished film
  (its title, scenes, credits and subtitles) into a FilmCraft project and opens it to cut by
  hand: `nemo film edit`. The Animator opens OpenToonz for cel animation and renders a
  saved scene's frames into a video: `nemo film animate`. OpenToonz is Windows only for now.
- **Computer Lab: the Rebuilder** opens Craft Anything, which studies a site, app or game you
  own or may examine and has your own signed-in coding agent build your version. Nemo never
  signs in or sets it up for you. `nemo rebuild`, `nemo rebuild doctor`.
- **Every department laid out like the Workshop:** its own list, a New button, a tab for the
  chosen item with buttons for what can be done with it, and the painted room as the Team tab.
  Each department's ask box keeps its own work and loads the language model a request needs.
- **Art Studio: a relief or lithophane from a picture** on the pictures shelf, checked like
  any model and ready for the Print Shop. `nemo model relief`.
- **Nemo signs its paintings.**
- **NemoIso:** SoundCraft, FilmCraft, Craft Anything and Matchering are in the image. Each
  program was run under an emulated processor without AVX before being added.
- Every new program is pinned by its maker's sha256. NemoDoc fetches them on Windows
  (`-SkipCrafts` leaves them out), and the Doctors' tool check looks for newer releases.

### Fixed

- **Battery designs.** The power planner now counts everything a board feeds through the
  step-up converter the board needs, as the current check does. Before, it could recommend a
  cell the check then failed.
- Choosing a battery option now replaces the old cell instead of adding a second one. If
  the new parts no longer fit, the box grows to fit them.
- The schematic keeps a battery chain's links and negatives as separate nets. They had been
  merged by name, which put the charger's protection out of circuit on the schematic (the
  wiring harness was right).
- The size check now lays parts out the way the concept and enclosure steps do.
- A memory card is described as what the player holds, not listed as a part to wire, and
  questions about it are answered from the maker's rules.
- A USB socket is only kept when a USB device is asked for: "rechargeable over USB" is the
  charger's job.
- A spelling suggestion that only adds or removes a hyphen no longer stops a run.
- A cell feeding a 5 V board now gets the library's boost converter.
- Films: each scene is painted from its own seed, so scenes no longer share one layout, and
  the colours a scene's text gives are put into its picture.
- Theatre: a double-click or Enter plays the chosen video or picture. On Linux, Nemo now
  steps aside so the player window is not hidden behind the department.
- The image build no longer downloads llama.cpp's web page, which had stopped the build.

### Known limits

- New program windows have not yet been tried on the 2011 test laptop. Its graphics have no
  Vulkan; FilmCraft has a software mode.
- OpenToonz has no Linux release, so the Animator is not on NemoIso.
- Craft Anything needs the internet and a coding agent you sign in to yourself.

## 0.1.0, 11 November 2026

First public test release.
