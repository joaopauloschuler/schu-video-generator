# schu-space-simulator

Fly **Runway to Kestrel** from a standing start to Port 03, or open **Missions** (**M**) to fly home, rescue a crew, land on the Moon, ride a giant storm, explore a black hole, deflect an asteroid or practice a shorter approach.

From the repository root, run `python -m http.server 8000 --bind 127.0.0.1` and open [the simulator](http://127.0.0.1:8000/games/spacesimulator/) in a WebGL 2 browser. The game loads the repository’s Three.js and vidgen modules locally.

## Universe

Choose **Missions → Universe** or [launch Universe](universe.html). You start at Saturn aboard Solstice or resume your saved voyage. From [Shipyard](shipyard.html), choose **Universe → Continue** to keep your progress. You can borrow Cirrus with any ship.

### First field trip

1. In Saturn orbit choose **Expedition → Follow** (**G**) to fly the Cirrus skiff. Leave the jets off as the grazers feed. Use **Photo** (**C**) when the brackets turn turquoise. Name the species in **Journal**. Download the full PNG before your next shot or reload.
2. **Resume survey** and use **Next** (**N**) to photograph a calf. Choose **Return to ship** and analyze the pair at the bridge or a science lab. Two different behaviors also count.
3. In safe orbit, advance **+500 yr** twice in **Journal** and revisit the herd. Compare markings across a millennium. Calendar jumps affect every settlement and freight route.

### Exploring a settlement

At Saturn, open **Genesis**, scan Cinder and mine Iron spine. Fly to Mars via **Navigation**, then choose **Genesis → Found settlement**. In orbit above a settlement on Mars or Proxima b, clear any crew alarms and choose **Genesis → Visit city**. **Journal** offers shortcuts to Lantern grove and Glass Lake.

- **Deck → Lift to street** (**E**). Walk with **WASD** or the arrow pad and drag to look. Use **Find a place** for the field lab, café or hangar. Press **E** to enter and again to interact. **F** hides the deck controls. **Ship** or **Esc** returns you to orbit.
- **Rover**. Select Summit pass and tap **Guide** or drive with **WASD**. Park with **E** to hike. Use **+1 mo** to follow weather and ice through the seasons. At Lantern grove, try **Night → Wildlife** (**N**) to frame a photo. Stop at Glass Lake to **Dive** (**B**) even in winter. Watch for patterns in the lights.
- **Fly** or board at the hangar. Launch your ship with **Orbit** (**O**) and choose **Land** to return. On the pad choose **Try Cirrus → Hot vent** to see how warm air powers lift.

### Engineering a world

Select a settlement in **Genesis**. Under **Station & elevator**, build the **Spin ring** and advance to opening. Add spokes or build a **Space elevator** and ride it from the city. In **Comets, mirrors & swarm**, divert comets into a reservoir or ice ring, focus mirrors on the lake and route Dyson swarm power. Watch construction from the deck as you advance years, then revisit local wildlife.

### Flight and settlement controls

- **Fly and explore.** Follow the amber objective. Choose **Steer** or use **W/S** for nose down/up, **A/D** to bank and **Q/E** to yaw. **Translate (Z)** switches **WASD** to thrusters. **R/F** move up/down and **B** brakes. **P** pauses and **?** opens the guide. **Aboard** engages autopilot. Drag to look, push off with **G** or use **Rooms** to reach a gravity ring or hatch. **Crew** handles alarms, repairs and spacewalks.
- **Settle Proxima b.** Build an orbital factory on Mars. Advance a year, then embark 12 settlers and their landing kit. At Proxima b, found a settlement, build another factory and advance three years for supplies. Build a radio observatory and check **Radio** for a pattern. Use **Freight** for recurring shipments. A fission plant and climate array can turn decades of fuel and components into a new landscape.

**Voyage** lets you start with a Shipyard draft or saved design. One voyage autosaves in this browser when storage is available. **Replace voyage** clears its colonies and journal but keeps Shipyard designs, fleet and missions. Time stops when you leave.

The game compresses altitude and travel time. **Skip crossing** still advances the calendar. A tender assists launches and carries settlers and supplies. Terraforming, alien life and technology, and the twin sunset at Proxima b are fictional.

## The Shipyard

Choose **Missions → Shipyard** or [open the hangar](shipyard.html). Pick a starter in **Library**. Drag blocks onto cyan sockets or choose a part, then tap a socket. **Edit** lets you rotate, resize, mirror, move or inspect a block. Keep up to 256 blocks connected by faces to a command root. **Save** keeps a design on this device. **Library** also imports and exports JSON blueprints.

To move a branch or wing, choose a block under **Edit → Move section**. Tap adjacent blocks to adjust the selection, pick a pivot and choose **Lift section**. Rotate with **X**, **Y** or **Z** (hold **Shift** to reverse). Tap a cyan socket or choose a cell and press **Attach**. Symmetry pauses during the move. **Esc** cancels and **Undo** reverses the whole move.

**Test the current design.** Choose **Test in orbit**, **Test on runway** or **Test on launchpad** below the preview. Both ground tests start at rest. Try Swift at full throttle on Runway 36 and keep level until liftoff. On the pad, raise Kite’s throttle until thrust exceeds weight. Cut with **X** and use short burns to touch down upright below 1.5 m/s. **Retry** resets the same test.

**Try the big wings.** Choose **Library → Falcon → Test on runway**. Use full throttle and hold level to lift off near 57 m/s. Above 115 m/s press **H** or tap **Sweep** for speed. Sweep in orbit for docking clearance. **Extend** before slowing to land. Under **Atmosphere**, fit long glider wings for a lower stall speed or delta wings for fast flight and reentry. **Balance** shows lift relative to mass. Engineering estimates stall at sea level without field lift.

**Steer.** Tap for fine control or hold to turn faster. **W/S** pitch down or up, **A/D** bank and **Q/E** yaw. For docking, toggle **Translate (Z)** to move with **WASD** and **R/F**. EVA always uses these movement keys.

**Turn a heavy ship.** Under **Parts → Command**, fit a **Reaction Wheel** near the mass centre or use a **Control Moment Gyroscope** for four times the added torque. Both draw continuous power and produce heat. Check **Systems** for available wheel torque. Cut thrust with **X** and steer to turn without changing your coast or spending propellant. Translation and braking still need RCS.

**Balance a burn.** Press **B** to see the initial turn under full thrust with Assist off. **Engineering** (**Checks** on phones) estimates how long Assist can oppose that torque. In flight, **Gyro** shows the share of available torque in use. **Hold** estimates time until the first wheel fills at the current load. Fuel burn can change the estimate.

Cut or reduce thrust before saturation. Wheels store angular momentum on each axis, even while coasting. Check **Systems** for the stored amounts and apply opposite torque to unload a wheel. For longer burns, centre thrust on the mass centre or add gyros.

**Aim for a burn.** In Earth tests, keep **Assist** on and choose **Prograde** to face along your velocity or **Retrograde** to face against it. The wheels track climbs and descents. Wait for **Aligned**, then set throttle yourself. Tap the same button or steer to release. EVA, switching off Assist or slowing below 0.5 m/s also releases the hold.

**Change the view.** Press **C** to cycle cameras. Even while paused (**P**), use **arrows** or drag to look around, pinch or scroll to zoom and press **Home** to reset. **Flyby** tracks successive passes from fixed points ahead of you. On the pad or runway, **Ground tracking** watches liftoff and switches to Flyby at 5.5 km. **Orbital map** fills the flight window with your projected coast in Earth tests.

**Test an orbit.** Choose **Orbit at 200 km → 100% · Circular**, then **Test in orbit**. The engines and field start off. At 7,788 m/s gravity bends the coast into a circle. Try 0% to drop straight down, 90% to reenter, 110% for an ellipse or 142% to escape. Runway and launchpad tests use the same Earth gravity, atmosphere and landing model.

**Open Flight path.** The white dot marks your ship. The mint line projects a coast with no thrust or drag and the current fraction of weight canceled by the field. The blue ring marks 100 km. The projection updates as you maneuver or heat runs out. Coast speed reaches 600× in space while power and heat continue to change. Steering, thrust and atmospheric entry restore 1×. With Black Swan at circular speed, choose **Offset 50% of weight** for a parabolic escape while the field holds.

**Try antigravity.** Choose **Library → Cirrus → Test on runway** or fit a **Contraentropic Device** under **Parts → Power**. Its fictional Searl-inspired rollers draw heat from the air to generate electricity and antigravity. Adjust **Field** with **[** and **]** or use **Hover** (**G**). Cold or thin air reduces output. In vacuum, use onboard heat or solar thermal panels.

**Missions → Silent Flight** teaches the field controls. Fly your sailplane or borrow one, pass through both rings with the field off and land between the amber lines. Choose **Auto-fly** for a demonstration.

**Fly a sailplane.** Choose **Albatross**, **Dragonfly** or **Condor** in **Library**, then **Test on runway**. Tap **Rise** (**R**) on Runway 36. Rise aims for 147% of your weight at rated intake. At 65 m choose **Hover** (**G**) and let the climb settle. Tap **Glide** (**X**) to switch off the field. Leave **Assist** on as the nose dips to build airspeed. Hold **A** or **D** to bank, then release to level the wings for landing. For a straight runway landing, leave the controls centered. For a faster climb, raise the **Field** slider to full power.

**Take Black Swan to space.** Open **Library → Black Swan** and choose **Test on runway**. Press **R** once. Two concealed devices draw heat from air, then from the black collectors that extend behind the wings. Keep them tracking the Sun at 1 AU. Press **G** near 148 km to coast up to a hover around 200 km. For a quick start choose **Engineering → Hover at 200 km**. This is a stationary hover. **X** switches off lift and gravity pulls you down. A full 2 kWh keel reserve keeps you hovering for about 17 minutes in eclipse.

**Meet Meridian and fly home.** Choose **Library → Ion Swan → Fly round trip**, or start from **Flight path** while parked in **Test on runway**. Follow the climb to 200 km, the ion burn and the close pass in **Formation**. After a full unpowered orbit, Ion Swan turns, brakes and lands back on Runway 36. The burns run at up to two simulated days per second. **Replay** uses viewing time. Pause with **P** or take control at 1× with **X**, steering, throttle or a velocity hold.

**Fly Ion Swan.** Choose **Library → Ion Swan → Ion flight** for a sunlit 200 km Earth hover. **Auto insert** checks xenon, power and cooling before burning at full throttle. By default, one second advances a simulated day. At 7,788 m/s the drive and lift field switch off. The ring traces one unpowered orbit at 1,000×, then **Orbit verified** appears and time returns to 1×.

Use **Time warp** to change pace and **P** to pause or resume. **Cut** (**X**) stops thrust and cancels automation. To fly manually, use the throttle or **Full**, then choose **Verify orbit** after cutoff. This trial assumes continuous sunlight and no drag. The camera and clouds move more slowly during time warp.

**Test solar heat in orbit.** In **Power**, add a **Contraentropic Device** and two **Solar thermal panels** to a capsule. Add a radiator for long flights. Each matte black panel represents a 20 m² collector at standard size and absorbs 95% of incident sunlight. **Systems** lets you deploy and track the Sun, lock the panels to the ship, stow them, simulate an eclipse or change the Sun distance. At 2 AU they collect a quarter of the heat at 1 AU. The separate **Solar array** still supplies electricity directly.

**Fly through eclipse.** Pair a **Nuclear Thermal Reactor** in **Power** with a **Contraentropic Device** and a radiator. A standard reactor supplies 150 kW of heat even in darkness. Use **Systems** to adjust output or make an emergency stop. Unused reactor heat warms the hull. At 90% heat the reactor trips. Cool to 50% or below and choose **Restart**.

**Store heat for later.** Fit a **Thermal Battery** under **Power**. A standard battery starts empty, stores 90% of incoming heat up to 12 kWh and transfers up to 150 kW each way. Lower **Field** to save more heat. If Field or Hover keeps calling for heat while the reserve is empty, choose **Systems → Hold charge** to let it fill. Choose **Allow discharge** to use it.

**Read engine heat.** Compare **Engineering → Full throttle** with **Systems → Heat recovery** in flight. A half-size methalox engine burns 15.24 kg/s at full throttle, leaving 53.46 MW of heat in the walls and hot gas after powering the jet. **Engine recovered** adds the direct device draw and the net heat stored in the Thermal Battery. The battery can charge even with Field off. Charging losses warm the hull. Unused gas escapes with the exhaust.

**Recover waste heat.** Raise **Field** or add devices to draw more heat. A Contraentropic Device takes engine wall and reentry heat first, then equipment heat from RCS, fission reactors and powered blocks. Only reentry and equipment have an 80% collection limit. Electrical loads need starting power. Even in vacuum, cooling a hot hull takes priority over tapping hot gas. **Systems → Bypass recovery** stops collection and hull draw. Choose **Resume recovery** to restore both.

**Engine assumptions.** The simulator subtracts the jet’s kinetic energy from 10.02 MJ/kg for methalox including oxygen, or 43 MJ/kg for kerosene with 50 kg of air per kg of fuel. Nuclear thermal and fusion drives send 90% of their input into the jet. Ion drives contribute only electrical waste heat.

**Field** controls how much heat the device converts. Air, sunlight and thermal reactors can also supply heat. Stored heat covers shortfalls. The device converts 40% to electricity even in zero gravity. At standard Earth gravity (9.80665 m/s²), each watt of absorbed heat gives 1 N of lift. Lift scales with local gravity and acts through the centre of mass in the opposite direction. In Earth test flights this reduces the inward acceleration and raises the orbit.

**Compare gravity.** Choose **Library → Black Swan → Test in orbit → Systems → Test gravity**. Raise **Field** and switch between local Earth gravity, Moon, asteroid, deep space and zero gravity. With steady heat and mass, weaker gravity gives less lift and the same percentage of weight relief until gravity reaches zero, where lift stops. The presets change gravity alone. With a fixed nonzero gravity preset, Flight path projects the next ten minutes.

**Creative** lets you launch with warnings. **Engineering** checks the 65,000-credit budget, power, fuel and joint loads. Both simulate off-center thrust, fuel use, heat and damage. In **Translate** mode, tap **W** to thrust forward. **B** brakes and **P** pauses. The highest numbered stage drops first. In orbit, use **Systems → Simulate impact**, start **EVA**, approach within 2.4 m and choose **Repair**. Hold **Reel in** to board.

Choose **Earth orbit** or **Earth airspace** in **Fleet**. **Commission** keeps the ship and its flight progress on this device. Try **Station approach**, brake below 0.55 m/s as the ports align or use **Auto-dock**. Repair and refuel at a station with an arm, undock or permanently weld the ships together. To rebuild a free orbital ship, choose **Refit in editor**, then return to **Fleet → Apply refit**. **Loaded carrier** starts with a tug ready to launch.

**Missions** runs fresh trials. Fly Kite through Kestrel’s gates or take an equipped design to Titan, Europa or Proxima. Expeditions also offer loaner ships. **Auto-fly** demonstrates each course. Trials and test flights leave fleet and story progress unchanged.

Open **Studio** for a 12-second turntable or **Replay** during flight for the latest 30 seconds. Scrub to save a clean **PNG** or export the whole clip as a silent HD movie. Keep the tab visible during real-time export. Browsers without WebM or MP4 recording still support PNG. Export before retrying, switching ships or leaving the flight. Close Replay and choose **Resume** to continue.

## Interstellar — The First Crossing

Choose **Missions (M) → Interstellar** to launch from Runway 36 or resume your crossing. **P** shows help and **R** restores the latest safe checkpoint. The browser saves your outpost and field reports when storage is available. Practice leaves them unchanged.

- Dock at Kestrel, hold **E** to refuel and tap **Space** to start assembly. Center each module with **WASD**, tap **Q/E** to level it and hold **Space** to dock. Hold **Space** again to unfold the sail.
- Follow the beam with **A/D**. Tap **WASD** to move the dust shield. During the spacewalk, steer with **WASD**, release to stop, hold **Space** to patch and tap it at the airlock. Tap **Space** to arm the brake and again in the green band.
- Center over Dusk pad with **WASD** and hold **E** below 12 m. Drive with **WASD** and hold **Space** at each work site. Log the radio message with **Space**. Tap **Q** for flare protection.
- **E** switches between rover and aircraft on the runway. Hold **W** to launch, turn with **A/D** and adjust height with **W/S**. Tap **Space** to scan each site at 35–130 m clearance. Hold **E** when aligned to land. In the rover, hold **Space** at the spring and then at the lab. Surveys can continue indefinitely.

The compressed 4.24-light-year flight models time dilation, stellar aberration and Doppler shift. The flybys exaggerate the planets’ sizes and line up Earth, Saturn and Neptune for the view. The propulsion, tidally locked landscape, atmosphere and possible signs of life are speculative.

## Titan — The Orange Frontier

Open **Missions (M) → Titan**. Choose **Free exploration** to fly over Kraken Mare immediately, or launch the **Expedition** from Runway 36. Each has its own checkpoint. **P** opens help and **R** restores the latest safe checkpoint. The two flights share a survey atlas. Practice leaves it unchanged.

- **Outbound.** Dock at Kestrel and hold **E** to refuel. Press **Space** to plan the transfer and again to launch. **Q/E** change time warp and **Space** switches views during coasts. Center the Cassini Division crossing with **A/D** and steepen with **W** while keeping enough fuel for Earth. Bank with **A** or **D** at Titan. Deploy the chute with **Space** at 400 m/s or slower, before 95 km.
- **Fly and sail.** Open the atlas with **M** to select a site and set a waypoint. Turn with **A/D**, climb or descend with **W/S** and scan with **Space**. Over open sea, release **S** at 1,000 m and hold **Q** through splashdown. Sail with **W/S**, release to stop and tap **Q** to sample.
- **Dive.** Stop over Echo Rings or Sunken Spires. Tap **Space** to dive. Use **WASD** by compass and **Q/E** for depth. Stop in each amber circle at the indicated depth and tap **Space** for sonar. Rise beside the boat and tap **Space** to dock.
- **Return.** Tap **E** to take off. With a profile aboard, use **Auto guidance** to find the carrier at 1,220 m. Tap **Space** within 500 m at cruise speed, then again to launch. Aim the Titan flyby and Earth approach with **A/D** and confirm with **Space**. Bank on reentry and brake to a stop on Runway 36.

The transfers and ascent use guided trajectories and time warp. The landscape, weather and sonar discoveries are speculative. The view of Saturn above the clouds is stylized.

## Europa — Beneath the Ice

Open **Missions (M) → Europa**. Launch from Runway 36 and dock at Kestrel. Hold **E** to refuel and load the cryobot, sub and vial. Press **Space** to depart.

- Tap **A/D** to aim the Venus and Earth flybys and **Space** to commit. **Q/E** change time warp and **Space** toggles the map during coasts. At Ganymede the first steering tap starts an eight-second approach. Lock the pass with **Space**. Choose a route through Jupiter’s radiation belts with **A/D**, balancing fuel against hull damage.
- Press **Space** to capture at Europa. Steer the gold marker into the ring with **WASD** and release to brake. Hold **E** for the last 9 m. Press **Space** to deploy the cryobot. Melt left, straight or right with **A/E/D**. Avoid the orange rocks and release to cool at 75% heat.
- Tap **Space** for sonar at the bore and again in the cave. Use **Q/E** to dive or rise and **WASD** to steer. Release to stop near the vent. Tap **Space** to engage the arm, aim with the same keys and hold **Space** to seal the vial.
- Retrace the tether to the bore. Tap **Space** to dock. Hold **E** to winch the vial up and **Q** to ease tension. Launch with **E**, press **Space** above 90 m to turn and again at 100 km to enter orbit. Dock, fly home via Ganymede, bank on reentry and brake to a stop on Runway 36.

The transfers and climb use guided trajectories. The clock compresses years of travel and days of melting. The ice, ocean, vents and sonar contacts are speculative.

**P** shows help. **R** restores the latest Europa checkpoint. Resume or confirm a fresh start through **Missions**. Europa, Mars and Moon saves are independent. Practice and recorder takeovers leave them unchanged.

## Mars Sample Return

Open **Missions (M) → Mars Sample Return**. Launch from Runway 36 and dock at Kestrel. Hold **E** to refuel and load the drone, then press **Space**.

- On each transfer, choose speed with **W/S** and center the launch window with **A/D**. Press **Space** to burn. **Q/E** change time warp and **Space** switches views. At midcourse, trim the pass with **A/D** and confirm with **Space**. Press **Space** again at arrival.
- At Mars, hold **A** or **D** to bank. Press **Space** at 540 m/s above 3 km for the chute. At 42 m, steer the gold marker into the ring with **WASD**. **Space** hovers. Hold **E** for the last 8 m.
- Fly the drone with **WASD**. Hold **Space** over the seam to scan, tap to land, then pulse to drill. Release to cool. Fly back and hold **Space** over the lander to deliver the sealed core.
- Hold **E** to launch. Press **Space** above 120 m to turn and again at 250 km to enter orbit. Dock manually from 20 m, plan the Earth transfer and bank immediately on reentry. Land and brake to a stop on Runway 36.

**P** shows help. **R** restores the latest Mars checkpoint. Resume through **Missions** or confirm a fresh start. Mars and Moon saves are independent. Practice leaves both unchanged.

## Earth–Moon Odyssey

Open **Missions (M) → Earth–Moon Odyssey** for one continuous round trip. The mission clock includes time warp. Fuel shows remaining Δv in m/s, including boosters at launch. Hard landings, rough docking and fast rover driving can damage the hull.

- Launch and dock as below. Hold **E** at Kestrel to refuel and load the seismic kit, then press **Space**.
- On both transfers, tap **W/S** to adjust the burn and **A/D** to change its timing. Press **Space** when aligned. During the coast, **Q/E** change time warp and **Space** switches views. Press **Space** again on arrival.
- Choose **A** for Echo Plain or **D** for Dawn Rim. Press **Space** to descend. Land as in Lunar Cargo Landing using the separate descent allowance.
- Press **Space** to deploy the rover. Turn with **A/D** and drive with **W/S**. Hold **Space** at the survey site to install the station, then at the lander to board.
- Hold **E** to launch, press **Space** above 45 m to turn and press **Space** at 100 km to enter orbit. Plan the Earth transfer, bank immediately on reentry and brake to a stop on Runway 36.

**P** shows help. **R** restores the latest checkpoint. Return through **Missions** to resume a saved Odyssey or confirm a fresh start. Checkpoints last for this page only if storage is unavailable. Rewinds and recorder takeovers are practice and leave the official journey unchanged.

## Expedition

Open **Missions → Expedition** and launch from Runway 36. Choose rescue or lunar cargo, Jupiter or Saturn, then a black hole or asteroid mission before flying home. Each choice locks when you launch.

Start with two spares. Each failed leg uses one. Fail with none left and the expedition ends. After leg two, dock in the optional **Halo run** to earn a spare. A miss costs nothing.

Return through **Missions → Expedition** to see your medals or restart the current leg. The browser saves your route on this device when storage is available. Single missions, rewinds and recorder takeovers leave the expedition unchanged.

## Runway to orbit

- Hold **E** to reach full power. Release to keep that setting or press **Q** to reduce it. Steer with **A/D** and brake with **Space**.
- At **80 m/s**, hold **W** to raise the nose to **30°**. **S** lowers it. In flight, **A/D** bank the plane. Flight assistance holds pitch and the climb accelerates to 12×.
- At **150 km**, hold **Space** to level out. Stay within 5° of level and reach **7,700 m/s** before passing 300 km. Assisted insertion switches to the docking camera 124 m from Kestrel. Release the controls and use fresh presses to maneuver.

## Kestrel to Runway 36

- Back away with **Q** until 16 m clear. Hold **E** and release at **90 m/s** of retrograde burn. The entry corridor accepts 75–105 m/s within nine seconds.
- If you rewind into the entry corridor during the burn, press **Space** to coast into reentry without adding thrust.
- Hold **A** or **D** to bank through peak heating until below **15 km**. **W/S** adjust pitch and drag. **Space** levels the wings and resets trim. The descent accelerates up to 18×.
- At **225 m**, hold **Q** to slow to 90 m/s. Release to glide. Tap **A/D** to line up and hold **W** at **12 m** to flare.
- Touch down within 24 m of the centerline at up to 110 m/s, 3 m/s sink and 8° bank. Hold **Space** to stop on the runway.

## Orbital Rescue

Lark is disabled half an orbit ahead. The map shows your trajectory in mint, Lark in amber and the intercept in blue. The clock measures pilot time. Oxygen follows orbital time at up to 600×.

- Choose **Q** for a fast descent with about 134 seconds of oxygen left at intercept, or **E** to nearly double your docking fuel with about 53 seconds left.
- Coast on the lower orbit. Tap **E** in the amber window to arm the assisted transfer back up. Tap **Space** in the match window to cancel relative velocity.
- At **124 m**, dock manually before oxygen or fuel runs out. The header shows oxygen in minutes and seconds and available thrust as Δv in m/s. Braking costs fuel too.

## Lunar Cargo Landing

- Hold **Q** to maintain your vertical speed. **E** adds lift and overrides **Q**. Release both for free fall.
- Steer with **WASD** and stop horizontal drift with **Space**. Every thruster uses fuel. The cross and header predict where and when you would touch down if you cut thrust now.
- Land within **6 m** of center, with at most **2.5 m/s** sink and **0.9 m/s** drift. Precision, gentle contact and fuel left earn points.

## Jupiter and Saturn Stormrider

- Dive with **S** and release to level. In the sample layer, hold **E** for two seconds. Deeper gas earns more points. Stay below 2.72 bar.
- Bank with **A/D** toward the arrows. Hold **W** inside the updraft to climb and **Q** to counter the wind. Saturn's wind reverses between two jets. Follow the second set of arrows to break through the ammonia clouds.
- Get under the balloon carrier and hold **Space** inside its 38 m capture window for two seconds before it leaves at 48 seconds.

## The Last Signal

- Use **WASD** and **Space** to drop a relay inside each ring. Wider spacing speeds up reception. Steer to the image with the shorter delay and hold **Space** to tune in.
- Hold **E** to spiral below four horizon radii. Release to hold orbit. Hold **Space** to recover at least half the data. A closer pass reveals more detail and costs more time.
- Hold **Q** to escape to eight radii. The fleet leaves at 52 seconds on its clock. **Margin** already subtracts the flight home. The assisted spiral approximates time dilation with a succession of circular orbits.

## Move a Mountain

- **W/S** choose slow, reverse or rapid spin before the first mount. **A/D** select a socket. Tap **Space** to mount Q, then choose a different socket for E and tap **Space** again.
- Hold **Q** or **E** to push along its arrow. Adjacent engines can fire together. Opposite engines cancel together, so alternate them half a turn apart. Each has 3.8 seconds of fuel.
- Move the projected cross off Earth. The red X marks the original collision course. Aim for the gold ring to score extra points alongside clearance and remaining fuel.
- Press **Space** to commit or wait for the 24-second burn window to close. The flyby accelerates the predicted straight-line coast. The camera enlarges the asteroid for visibility. Retry rewinds to before the coast.

## Flight deck

The clock starts on your first control input. In single missions, **R** restarts the selected mission and **Next** launches the next mission after a successful flight.

Finish for bronze or meet the board’s silver and gold targets. Your browser saves your best points or fastest time for each mission when storage is available. Rewinding turns the attempt into practice until you restart.

After a failure, **Retry** (**Practice** on multi-leg trips) rewinds about three seconds, stopping at your last retry or takeover. **Fly again** or **Restart official leg** starts over.

## Flight recorder

Open **Flight recorder** after any finish. Drag the timeline or use **←/→** to step through the flight. **Jump to…** goes straight to a stage, gate crossing or the result. Press **P** to play or pause and tap **1×** to change speed. **Debrief** or **Esc** returns to the original result.

If three seconds is too late, rewind farther and choose **Take over**. Your next flight input resumes from that point in practice. The new flight replaces everything after that point. Starting over clears the recording.

## Approach and docking

In **Runway to Kestrel**, **Halo run** and **Orbital slalom**, cross the bright mint gates in order. Blue gates show the route ahead. The diamond, distance, offset and dashed ring follow the active gate. Keep the offset within its radius at the crossing. Once you clear the last gate, the sights and speed limits switch to the docking port.

- Hold **W A S D** to move up, left, down or right. If the port is outside the flight view, follow the green chevron until the diamond appears. Center the diamond on the crosshair.
- At the port, the dashed ring marks the 0.35 m offset limit. Aim to keep the diamond’s center inside it. The ring hides when it would be too small or clipped, or when the chevron appears.
- Release to coast. Apply opposite thrust or hold **Space** to brake on all axes.
- Hold **E** to approach and **Q** to reverse thrust. Use short pulses near the port.
- When **Ready for capture** appears, release thrust. The ETA under **Range** shows time to contact if you coast, even when the diamond is still moving into alignment.
- **Exit** under **Range** counts down up to three seconds before drift carries you outside the alignment ring. If you'd drift out before reaching the port at the closing limit, brake before approaching.
- Hold **Space** when **Brake now** warns of a miss, excess drift at contact or loss of alignment. The alignment warning turns urgent with half a second left.
- While you hold **Space**, the HUD predicts the outcome and ETA if braking still takes you to the port. Amber highlights an unsafe contact. If you’ll leave the practice area first, **Exit** counts down to that boundary instead. The timer clears if you’ll stop safely short.
- Stay within 15 m of the approach axis and 60 m of the port (180 m for Runway to Kestrel and Orbital Rescue). A warning appears if coasting outward for another half second would leave too little room to brake.
- At contact, keep offset at or below 0.35 m, drift at or below 0.15 m/s and closing speed at or below 0.50 m/s.
- Press **P** for pause and help. The on-screen controls also support touch.
- Hold **Enter** on a focused thruster button to fire it. **Space** activates the center control regardless of focus. An assistive click without a press duration fires for one physics tick (1/120 s).

Run the simulator tests from the repository root with `node --test games/spacesimulator/*.test.mjs`.
