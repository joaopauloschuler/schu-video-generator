# What exists already

For agents developing vidgen: look here before you write a function
([rule 3](CODING-AND-COMMUNICATION-GUIDE.md#3-before-adding-code-look-for-code-that-already-does-it)).
Paths are under `src/vidgen/`, or under `tests/`. A step that adds, renames or removes one of these updates the page.

**Music is made by the Synthesizer (`vidgen.studio`, on the building blocks of `music.py` and `sfx.py`). Extend it;
never write a second one.** A new instrument is an entry in `INSTRUMENTS`,
another setting of one that exists a line in `PRESETS`, a new effect goes in `studio/effects.py`.

| Need | Use | In |
|---|---|---|
| **Music** (stereo, 48 kHz) | | |
| read a score: a file, or a mapping | `load_music_score`, `parse_music_score` | `studio/score_file.py` |
| play a score | `render_music_score` | `studio/render.py` |
| the instruments; names for one with other defaults; one by its name, or an error with the nearest; everyday names (vibes, sax, drums), for that error only | `INSTRUMENTS`, `Instrument`, `PRESETS`, `find_instrument`, `NICKNAMES` | `studio/instruments.py` |
| play notes at chosen seconds on an instrument, in a script | `SoundTrack.play` | `sound_track.py` |
| the same as samples (what `SoundTrack.play` calls) | `render_placed_notes`, `PlacedNote` | `studio/render.py` |
| a MIDI velocity or a mark as dB | `note_dynamic` | `studio/patterns.py` |
| a tone from its harmonics, noise in a band, a seeded generator | `wavetables`, `read_tables`, `band_noise`, `seeded` | `studio/additive.py` |
| a blown note: attack, breath, vibrato, slurs, a section, brighter when louder; what an instrument gives it | `wind_note`, `Tube`, `Air` | `studio/winds.py` |
| the woodwinds made that way (clarinet, flute, whistle, ...) and the accordion, each a table of its harmonics; a new one is an entry | `WOODWINDS`, `Wood` | `studio/woodwind.py` |
| a drum hit by name; the hit of a General MIDI drum key | `kit_sound`, `hit_name` | `studio/kit.py` |
| a struck or plucked note from a table: per partial its pitch ratio, level and decay at some keys, interpolated between them, and the stroke's noise | `NoteTable`, `rung_note` (every pitch as loud, damped over its last moments), `table_note` | `studio/partials.py` |
| the bars made that way (marimba, celesta, ...); a new one is an entry | `MALLETS` | `studio/mallets.py` |
| the pianos made that way (a grand, an electric one) | `PIANOS` | `studio/piano.py` |
| the plucked strings (guitars, harp, harpsichord, a pizzicato section): a table with `stiffness`, its rows points of curves over the harmonics | `PLUCKED` | `studio/plucked.py` |
| a note repeated without sounding like a machine: `Instrument.takes`, and which way is next | `turns` | `studio/additive.py` |
| noise in bands that each die at their own speed (cymbals, shakers, snares) | `noise_bands` | `studio/percussion.py` |
| effects of a track: reverb, echo, a filter that moves, stereo width | `reverb`, `echo`, `swept_filter`, `widen` | `studio/effects.py` |
| a score's notes with their times, without playing it | `score_events` | `studio/events.py` |
| notes, keys, chords (Roman or by name), voicings; pitches are MIDI numbers | `note_number`, `note_name`, `pitch_class`, `parse_key`, `parse_chord`, `led_voicing` | `studio/theory.py` |
| the frequency of a MIDI number | `_hz` | `music.py` |
| tempo, pitch classes and key heard in a sound | `tempo`, `chroma`, `key` | `studio/measure.py` |
| a report on a piece (level, tempo, clashes, loop) | `check_music_score` | `studio/check.py` |
| notes composed from a mood (`music: {compose: ...}`) | `compose_piece` | `composer.py` |
| a composed score as a MIDI file | `write_midi` | `score.py` |
| a composed piece as an editable score file | `score_file_text` | `composed_score_file.py` |
| the built-in beds, and one as a loop | `BUILTIN_BEDS`, `bed_loop` | `music.py` |
| **Sound** (48 kHz arrays) | | |
| a built-in sound effect; a new one is an entry | `synthesize`, `BUILTIN_SOUNDS` | `sfx.py` |
| read a sound file, write a WAV | `decode_audio`, `write_wav` | `sfx.py` |
| a filter without delay: a gain per frequency | `_filtered`, `_lowpass`, `_highpass`, `_band` | `sfx.py` |
| the same filter round a loop, no seam | `_circular_filtered` | `sfx.py` |
| add a sound round a loop, no seam | `_circular_add` | `music.py` |
| cut lows and highs of a stereo loop, no seam | `_tone_filter` | `music.py` |
| a filter where nothing may sound before its cause (knocks) | `band_pass` | `sound_pieces.py` |
| envelopes, a tone, a room for one sound (`reverb` of the Synthesizer) | `strike_envelope`, `swell_envelope`, `sine_tone`, `add_room` | `sound_pieces.py` |
| a room, a phone or a pan for a voice | `stage_voice`, `VoiceStaging` | `staging.py` |
| pan music (linear law), round the loop | `_add_panned` | `music.py` |
| pan a mono sound, or balance a stereo one (equal-power law); only the two gains | `stereo`, `pan_gains` | `sfx.py` |
| sounds at chosen seconds; seamless noise; an ambience bed | `SoundTrack`, `band_noise`, `ambience_bed` | `sound_track.py` |
| the seamless ambience loops (rain, crowd, ...); a new one is an entry | `BEDS` | `ambience.py` |
| fades at the ends of a sound | `faded` | `sfx.py` |
| fades as a gain curve over times | `envelope`, `fade_shape` | `scoring.py` |
| loudness of a whole signal (LUFS), true peak | `integrated_loudness`, `measure`, `peak_envelope` | `loudness.py` |
| loudness of a short sound (its loudest 400 ms) | `loudness` | `sfx.py` |
| a true-peak limiter | `limit` | `mix.py` |
| **Narration and times** | | |
| the planned film: scenes, beats, words in seconds | `film_timings` | `film_timings.py` |
| a beat; its MP3 as it is played | `Project.beat`, `Project.narration_mp3` | `project.py` |
| when each word is said; where speech starts and ends; a file's length | `beat_word_times`, `speech_bounds`, `audio_duration` | `speech.py` |
| find a phrase among a beat's words | `find_words` | `word_anchors.py` |
| cut text into words, also Chinese and Japanese | `timing_units` | `text_units.py` |
| store a line that a script made | `save_line` | `narration_save.py` |
| write a subtitle file | `write_subtitles` | `subtitles.py` |
| **Motion and geometry, Python** | | |
| ease in and out; the same between two moments | `smoothstep`, `smooth_window` | `easing.py` |
| ease with a wind-up and an overshoot | `motion_ease` | `cartoon/motion.py` |
| an ease by name; values through keys; a smooth path | `ease_progress`, `keyed_values`, `path_curve` | `cartoon/keyframes.py` |
| a curve through points that never overshoots | `monotone_cubic` | `cellworld/cycle.py` |
| lines, arcs and smooth curves as Bézier pieces | `line`, `arc`, `smooth`, `flatten` | `cellworld/curves.py` |
| a convex hull | `convex_hull` | `iso_labels.py` |
| elbow or knee of a limb | `solve_two_bone` | `cartoon/limbs.py` |
| place things in the frame | `region`, `grid`, `place` | `regions.py` |
| text that fits; share steps over beats; axis ticks | `fit_text`, `measure_text`, `shrink_to_fit`, `distribute`, `nice_ticks` | `layout.py` |
| **Colours, pictures, video files** | | |
| a theme colour as hex | `resolve_color` | `helpers.py` |
| one colour over another; a text colour that reads on a fill | `mix_colors`, `text_color_on` | `charts.py` |
| contrast of two colours; brightness of one; hex to RGB | `contrast_ratio`, `relative_luminance`, `hex_rgb` | `lint/color.py` |
| open a photo upright; crop it to fill a box | `open_upright`, `crop_to_fill` | `pictures.py` |
| a video's size, frame rate and length | `probe` | `render/ffmpeg.py` |
| all frames of a video, scaled down | `decode_frames` | `motion_check.py` |
| one frame of a video | `read_frame` | `thumbnail.py` |
| labelled stills on one sheet | `contact_sheet` | `web/still.py` |
| **Web pages** | | |
| all motion: ranges, eases, values over time, shakes, a limb | `ramp`, `smooth`, `pop`, `track`, `curve`, `ring`, `joint` | `data/web/modules/motion.js` |
| record a trip and sample poses at any time in a web scene | `journeyRecorder`, `journey` | `data/web/modules/journey.js` |
| worlds, terrain seeds, climate and landing sites | `WORLDS`, `worldById` | `data/web/modules/planet-worlds.js` |
| seeded exoplanet systems, moons and canonical world IDs | `generateSystem(seed)`, `exoplanet(id)` | `data/web/modules/planet-exoplanets.js` |
| Earth, major rivers, coasts and biomes | `EARTH` | `data/web/modules/planet-earth.js` |
| liquid contact and floor elevations, depth in metres | `world.isLiquid(up)`, `world.height(up)`, `world.floor(up)`, `world.depth(up)` | `data/web/modules/planet-surface.js` |
| instanced plants and spherical clouds | `createVegetation`, `createClouds(uniforms, world, sky)` | `data/web/modules/planet-vegetation.js`, `planet-clouds.js` |
| sunlight through Earth cirrus, headlights and landing lights in mist | `Air.addCaster`, `Air.shadowsInto`, `vehicleLights(sky)`, `view.update(camera,{vehicle,weather})` | `data/web/modules/space-air.js`, `planet-clouds.js`, `planet-lamps.js` |
| cloud altitudes and ray intersections in metres | `DECKS`, `shellSpan`, `SHELL_GLSL` | `data/web/modules/space-clouds.js` |
| local time, body rotation, surface temperature, pressure and wind | `solarSecondsAt`, `solarState`, `conditionsAt` | `data/web/modules/planet-environment.js` |
| icy moons, Pluto, methane lakes and Europa’s buried ocean | `TITAN`, `EUROPA.iceThickness`, `EUROPA.oceanDepth(up)` | `data/web/modules/planet-ice.js` |
| gas and ice giants, storm clouds and floating laboratories | `GIANTS`, `giantGlobe`, `stormLayers`, `createAerostat` | `data/web/modules/planet-giants.js`, `planet-storms.js`, `planet-aerostat.js` |
| volcanic terrain, lava and vents | `VENUS`, `IO` | `data/web/modules/planet-volcanic.js` |
| volcanic plumes and windblown dust | `createParticles` | `data/web/modules/planet-particles.js` |
| Smooth vehicle panels, wheel arches and turned profiles | `vehiclePanels`, `passengerBody`, `sheet`, `lathe` | `data/web/modules/space-rover.js`, `space-craft.js` |
| Ambient occlusion for craft joints, vehicle bodies and wheel arches | `boxSpheres`, `bakeOcclusion`, `vertexOcclusion`, `bodyOcclusion` | `data/web/modules/space-craft.js`, `space-rover.js` |
| Seeded roughness, tiled noise, pavement and vehicle finishes | `surfaceMaterial(kind, options)`, `surfaceMap(kind)`, `tiledNoise`, `linearTile`, `scaleUV` | `data/web/modules/surface-maps.js` |
| spherical relief from noise and impact craters | `noise`, `craterField`, `impact` | `data/web/modules/planet-noise.js` |
| amphibious rover, pontoons and ice drill | `createWaterKit` | `data/web/modules/planet-amphibious.js` |
| globe-based dives, seafloor and ice ceiling | `createOcean`, `createSeabed` | `data/web/modules/planet-ocean.js`, `planet-seabed.js` |
| six-wheel rover on spherical terrain | `createPlanetRover`, `createMarsRover` | `data/web/modules/planet-rover.js` |
| Dry cities, motorway junctions, weighted routes and a reversible lap on solid worlds | `planetCivilization(world,{road,towns})`, `earthCivilization(world)` | `data/web/modules/planet-civilization.js`, `planet-colonies.js` |
| Solid worlds with graded cities, streamed roads and night driving | `createNetworkWorld(world,{towns,road})`, `createEarth()`, `createPlanetView(renderer,world,{cities})`, `view.update(camera,{driving,traffic,trafficRoad})` | `data/web/modules/planet-network-world.js`, `planet-network-view.js` |
| Highway surveys and spatial lookup | `buildHighways(world, graph)`, `edgeRoad(edge)`, `hubHeight(node)`, `nearby(up, metres)`, `locate(up)`, `project(up)` | `data/web/modules/planet-network.js`, `planet-network-road.js` |
| Motorway roundabouts, city feeders and parking | `network.trim`, `network.hub(node)`, `hub.route(from,to)`, `hub.foundation(up,ground,out)`, `hubMesh(hub,detail,material)` | `data/web/modules/planet-network-hub.js`, `planet-network-hub-mesh.js` |
| London Airport and Shipyard, Runway 36 and launch stand | `world.shipyard.toEarth(position)`, `toLocal(point)`, `runwayPose(along,across)`, `runwayOffset(up)`, `hub.route(edge,"shipyard")`, `runway`, `launchpad` | `data/web/modules/planet-shipyard.js`, `planet-airfield.js` |
| Flight keys, touch labels, stick and camera axes | `flightKeys`, `flightCode(code)`, `keyLabel(code)`, `flightAxes(held,translate)`, `cameraAxes(held)` | `games/spacesimulator/flight-keys.mjs` |
| Shipyard and mission camera rotation, zoom and shortcuts | `flightOrbit(canvas)`, `cameraLook(orbit)`, `cameraKeys(orbit)`, `cameraShortcut(event,keys,select,setView)` | `games/spacesimulator/yard-viewport.mjs`, `camera-controls.mjs` |
| Shipyard and mission flight deck, pads and touch events | `mountPilotDeck()`, `bindHold()`, `showPilotSettings()` | `games/spacesimulator/pilot-deck.mjs`, `pilot-deck.css` |
| Pilot holds, stick, throttle and body axes | `pilotInput()`, `bodyThrust(controls)`, `demandRate(controls,q)` | `games/spacesimulator/pilot-input.mjs`, `pilot-motion.mjs` |
| Sailplane angles, cockpit cues and wing or wheel contact | `flowAngles(bodyVelocity)`, `glideInstruments(f,assist,brake)`, `groundContact(ship,q,f)` | `games/spacesimulator/yard-glide.mjs`, `yard-hud.mjs`, `yard-launch.mjs` |
| Mission flight controls, attitude and recorder state | `missionPilot(flight)`, `pilotMode(flight)` | `games/spacesimulator/mission-pilot.mjs` |
| Mission, campaign and Shipyard expedition controls | `missionCommand(stage,code)`, `missionKey(stage,command)`, `missionAxes(stage,held)` | `games/spacesimulator/mission-keys.mjs` |
| One voyage for mission checkpoints, Shipyard fleet, Explorer and Glass Lake | `createVoyageSession()`, `session.storage`, `session.adapter(beforeWrite)`, `session.update((v,records)=>{...})` | `games/spacesimulator/universe-voyage.mjs`, `universe-operations.mjs` |
| Guarded travel and official campaign flights | `travelPlan(v,to,activity)`, `travelTo(v,to,{activity,confirmed})`, `createCampaigns(session,{confirm,blocked})`, `campaignSite(id,checkpoint)` | `games/spacesimulator/universe-travel.mjs`, `voyage-campaigns.mjs`, `campaign-route.mjs` |
| Fitted Kestrel approaches, Silent Flight and specialist expeditions | `prepareTrial(session,id,{draft,loaner,mode})`, `flightPlan(v,activity,route,support)`, `chargeSupport(v,id,seconds)` | `games/spacesimulator/yard-mission.mjs`, `campaign-route.mjs` |
| Manage the Earth fleet and switch flagships | `voyageFleet(session)`, `fleet.exchange(id,owner)` | `games/spacesimulator/yard-voyage-fleet.mjs` |
| Launch, resume and recover the voyage ship at Earth | `earthDeployments(session)`, `flightCheckpoint(s)`, `readCheckpoint(text)` | `games/spacesimulator/yard-deployment.mjs`, `yard-checkpoint.mjs` |
| Shared voyage, Earth orbit and Shipyard handoff | `createVoyageStore()`, `helmIssue(v,here)`, `earthFlight(v)`, `voyageFromEarth(flight,previous)`, `voyageCourse(store,id)` | `games/spacesimulator/universe-voyage.mjs` |
| Planet Explorer catalogue and guided voyage from orbit or a spaceport | `destination(id)`, `planVisit(session,url)`, `boarding(here,session.store)`, `departurePad(flight)` | `data/web/modules/planet-worlds.js`, `games/spacesimulator/mars-explorer-visit.mjs`, `mars-explorer-voyage.mjs`, `mars-explorer-route.mjs` |
| Mission and Shipyard gate and port decisions | `dockingResult(gate,readings,{eva,misaligned})` | `games/spacesimulator/flight.mjs` |
| Mission distance from Runway 36, common flight camera and Earth terrain | `runwayPosition(flight)`, `flightPlanet(renderer,local,storage)`, `flightEarth(storage)`, `flightGeography(world).pose(position)`, `toLocal(point)`, `floor(f,dx,dz)` | `games/spacesimulator/departure.mjs`, `yard-airspace.mjs`, `yard-geography.mjs` |
| City districts, landmarks and night windows | `network.hub(node).town`, `createCity(world,town)`, `city.update(camera)` | `data/web/modules/planet-districts.js`, `planet-skyline.js`, `planet-city.js` |
| regional routes, lane offsets, grades, crossings and stops | `motorwayFor(world)`, `createMotorway(world, spec)`, `ALPINE_ROUTE` | `data/web/modules/planet-motorway.js` |
| graded terrain and streamed roadway, tunnels and viaducts | `motorwayWorld(world, road)`, `createMotorwayView(road, {air, gaps})`, `roadBatch` | `data/web/modules/planet-motorway-view.js`, `planet-motorway-mesh.js` |
| distance boards, gantries, speed limits and shared sign textures | `motorwaySigns(road)`, `signedMesh(batch, faces)` | `data/web/modules/planet-motorway-signs.js` |
| exit ramps, return routes and service areas | `road.junctions`, `junction.route(direction, target, returnDirection)`, `junction.parking(direction, along, outward)` | `data/web/modules/planet-motorway-junctions.js`, `planet-motorway-access.js` |
| two-way traffic, safe gaps and vehicle rendering | `createTraffic(road, driver)`, `laneClear`, `stepTraffic`, `view.update(camera, {traffic})` | `data/web/modules/planet-motorway-traffic.js`, `planet-motorway-fleet.js`, `planet-motorway-view.js` |
| Off-world road vehicles and shared pressure cabins | `createPlanetRover(world,{racer})`, `createRover({offworld:true})`, `createRacer({offworld:true})`, `pressureCabin`, `servicePort`, `road.worldId` | `data/web/modules/planet-rover.js`, `space-rover.js`, `planet-motorway.js` |
| City trips, W1 laps, changing exits and resuming a drive on solid worlds | `createExpedition`, `journeyDefaults`, `startJourney`, `routeJourney`, `resumeJourney` | `games/spacesimulator/mars-explorer-expedition.mjs`, `mars-explorer-journey.mjs` |
| Planet Explorer route planner, terrain map and driving controls | `worldRoads`, `roadMap`, `motorwayPanel` | `games/spacesimulator/mars-explorer-world-roads.mjs`, `mars-explorer-road-map.mjs`, `mars-explorer-motorway-view.mjs` |
| motorway driving, guided turnoffs, charging and café visits | `driveMotorway`, `serviceBreak`, `upcomingTurns`, `selectExit`, `atStop`, `continueDrive`, `createExpedition` | `games/spacesimulator/mars-explorer-motorway.mjs`, `mars-explorer-expedition.mjs` |
| roads, terrain grading, airport and spaceport | `settlementPlan`, `settledWorld`, `createCity` | `data/web/modules/planet-settlements.js`, `planet-city.js` |
| guided descent, touchdown and launch | `createFlight`, `pickSite`, `createLander` | `data/web/modules/planet-flight.js` |
| Live motion blur on passing scenery, traffic and spinning wheels | `createPlanetMotion(renderer)`, `shutterSeconds(fps, shutter)`, `motionSetting()` | `data/web/modules/planet-motion.js`, `three-finish.js`, `games/spacesimulator/motion-setting.mjs` |
| Nearby vehicles and shores reflected in water | `createPlanarReflection`, `PLANAR_GLSL` | `data/web/modules/planet-water.js` |
| HDR reflections from a planetary sky, nearby worlds or a fixed light rig | `airEnvironment`, `craftEnvironment`, `rigEnvironment` | `data/web/modules/space-craft.js` |
| adaptive terrain, sky and lighting from orbit to the ground | `createPlanet`, `createMars`, `surfacePoint`, `sunAt` | `data/web/modules/planet-engine.js` |
| cube faces, geodesic travel and radial terrain in metres | `defineWorld`, `faceDirection`, `advance`, `marsHeight`, `marsSurface`, `marsGround` | `data/web/modules/planet-surface.js` |
| song time, reactions to notes, camera paths | `trackArrays`, `hitEnvelope`, `reactions`, `orbit`, `flyThrough` | `data/web/modules/music-time.js` |
| glowing lines, skies, crystals, star fields | `setStage`, `Glow`, `SkyDome`, `makeStarField` | `data/web/modules/three-kit.js` |
| finishing: bloom, depth of field, grain, shadows | `Finish`, `softShadows` | `data/web/modules/three-finish.js` |
| rover, hatchback and racer on a height field, parking gate, survey submersible | `createRover`, `createRoadCar`, `createRacer`, `finishMarkers`, `createSurveyROV` | `data/web/modules/space-rover.js`, `data/web/modules/space-rov.js` |
| Glass Lake terrain, dive lighting and underwater city | `lakeTerrain`, `waterOptics`, `cavern`, `marineSnow`, `createSeaCity` | `data/web/modules/space-lake.js`, `space-water.js`, `space-sea-city.js` |
| cabin parts, painted textures, rods and fittings | `cabinArt`, `texture`, `lampTexture`, `rod`, `span`, `bake` | `data/web/modules/space-cabin.js`, `data/web/modules/space-fittings.js` |
| soft bodies in one skin | `sculpt`, `Tube` | `data/web/modules/sculpt.js` |
| check the options a page module is called with (did-you-mean); a value as text for its error (NaN stays NaN) | `optionsOf`, `shown` | `data/web/modules/checks.js` |
| all page modules (space, title cards, camera looks, ...); a new one is an entry | `VIDGEN_MODULES` | `web/loaded.py` |
| draw a page: a clip | `make_web_clip` | `web/clip.py` |
| draw a page: one frame | `WebPage` | `web/page.py` |
| open a scene's page with all that it is given; a new `ctx` value goes there and into the clip's key | `scene_page`, `clip_inputs` | `web/clip.py` |
| the scripts behind `ctx.music`, `ctx.orbits`, ...; digests for the keys of what is kept | `HELPER_FILES`, `helper_source`, `helper_digest`, `json_digest`, `source_digest` | `web/helper_files.py` |
| **Fonts, files, downloads** | | |
| a font's file; the project's fonts; is a family there | `font_file`, `project_fonts`, `missing_families` | `fonts.py` |
| a font of Google Fonts into the project | `fetch_font` | `font_fetch.py` |
| download a file; call a paid API with retries | `stream_get`, `post_with_retries` | `httpapi.py` |
| replace a file whole; read a user's text | `write_bytes_atomic`, `write_text_atomic`, `read_user_text` | `fileio.py` |
| read YAML or JSON; a repeated key is an error | `load_yaml`, `load_json` | `yamlload.py` |
| params written shorter (one item for a list, a name for a mapping), in the JSON Schema too | `one_or_many`, `ShorthandModel` | `shorthands.py` |
| a CSV text as columns of numbers with units | `read_table` | `plotcore/data.py` |
| vidgen's cache folder for downloads | `cache_dir` | `fileio.py` |
| run ffmpeg | `find_ffmpeg`, `run_ffmpeg` | `render/ffmpeg.py` |
| **Test helpers** | | |
| a config, a project folder, files, a small clip | `minimal_config`, `make_project`, `write_files`, `write_clip` | `tests/conftest.py` |
| a YAML file as JSON values, for a JSON Schema check | `yaml_as_json` | `tests/conftest.py` |
| run JavaScript that imports page modules or three.js in Node: `run_in_node(tmp_path, script, data)` returns its list `out`; NaN and Infinity in it fail the test | `run_in_node` | `tests/conftest.py` |
| a recorded line with known word times, on request with mouth shapes | `record_line` | `tests/conftest.py` |
| skip a test without Chromium: a fixture, named first in the test's arguments | `needs_chromium` | `tests/conftest.py` |
| whether two renders draw the same: compare the frames as drawn, not the clips (x264 in PyAV may encode the same frames slightly differently) | `test_a_stage_draws_the_same_frames_every_time` | `tests/test_cartoon_stage.py` |
| a small project to render; a tone as MP3 | `write_project`, `make_tone` | `tests/test_render.py` |
| draw one Manim scene at 160x90, with where its objects are | `render_with_layout` | `tests/test_cartoon_stage.py` |
| the CLI's `--json` answer, checked | `run_json` | `tests/test_json_output.py` |

## Two exist: use the first

| Need | Use | In | Not |
|---|---|---|---|
| a move through keys on a page | `track` | `data/web/modules/motion.js` | `keyframes` in `data/web/modules/music-time.js` (older films import it) |
| play notes | `render_music_score` | `studio/render.py` | `render_score` in `synth.py` (hands `compose:` music's parts to the same instruments) |
| read a key or a chord | `parse_key`, `parse_chord` | `studio/theory.py` | `parse_key` in `composer.py`, `parse_chord` in `composer.py` (they call the first, and add what only `compose:` music needs: major or minor keys, each tone's scale degree) |
| "did you mean" in an error | `did_you_mean` | `errors.py` | `did_you_mean` in `cellworld/model.py` (names two, from further away; in `vidgen.api`), `did_you_mean` in `videogen/__init__.py` (in brackets, for the middle of a sentence) |
| a file's SHA-256 | `file_sha256` | `fileio.py` | `sha256_file` in `colab_vm.py` (runs alone on the Colab machine, without vidgen) |
