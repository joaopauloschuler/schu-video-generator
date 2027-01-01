# Shipyard engineering

[Simulator quickstart](../README.md) · [Shipyard basics](shipyard.md)

[Wings](#wings) · [Gyros](#gyros) · [Black Swan](#black-swan) · [Ion Swan](#ion-swan) · [Heat sources](#heat-sources-and-storage) · [Recovery](#heat-recovery) · [Gravity](#gravity)

## Wings

Choose **Library → Falcon → Test on runway**. Use full throttle and hold level to lift off
near 57 m/s. Above 115 m/s press **H** or tap **Sweep** for speed. Sweep in orbit for
docking clearance. **Extend** before slowing to land.

Under **Atmosphere**, fit long glider wings for lower stall speed or delta wings for fast
flight and reentry. **Balance** shows lift relative to mass. Engineering estimates stall
at sea level without field lift.

## Gyros

Under **Parts → Command**, fit a **Reaction Wheel** near the center of mass or a **Control
Moment Gyroscope** for four times the added torque. Both draw continuous power and produce
heat. Cut thrust with **X** and steer to turn without changing your coast or spending
propellant. Translation and braking still need RCS.

- Before flight, press **B** to see the initial turn at full thrust with Assist off.
  **Engineering** (**Checks** on phones) estimates how long Assist can oppose that torque.
- In flight, **Gyro** shows the share of available torque in use. **Hold** estimates time
  until the first wheel fills at the current load. Fuel burn can change the estimate.
- Check **Systems** for available wheel torque and stored angular momentum on each axis.
  Wheels retain momentum while coasting. Cut or reduce thrust before saturation and apply
  opposite torque to unload a wheel. For longer burns, align thrust with the center of mass
  or add gyros.

## Antigravity and sailplanes

Choose **Library → Cirrus → Test on runway** or fit a **Contraentropic Device** under
**Parts → Power**. Its fictional Searl-inspired rollers draw heat from air to generate
electricity and antigravity. Adjust **Field** with `[` and `]` or use **Hover** (**G**).
Cold or thin air reduces output. In vacuum, use onboard heat or solar thermal panels.

In **Missions → Silent Flight**, fly your sailplane or borrow one. Pass through both rings
with the field off and land between the amber lines. **Assist** starts on for this lesson.
**Auto-fly** demonstrates the course.

1. For runway practice, choose **Albatross**, **Dragonfly** or **Condor** in **Library**,
   then **Test on runway**. Tap **Rise** (**R**) on Runway 36. Rise aims for 147% of your
   weight at rated intake. Raise **Field** to full power for a faster climb.
2. At 65 m choose **Hover** (**G**) and let the climb settle. Tap **Glide** (**X**) to switch
   off the field. Keep the controls centered while the reaction wheels tip the nose down and the
   elevator pulls out of the dive. Albatross settles near 30 m/s.
3. Free flight starts with **Assist** off. Hold **A/D** to bank and use a little **Q/E**
   into the turn to keep the nose following the wings. Release to stop rolling. Use the
   opposite aileron to level. Enable **Assist** for automatic trim and leveling.
4. Tap **W** to gain speed or **S** to trade speed for height. Pulling too hard can stall
   the wings even in a fast turn. Ease the nose down with **W**, regain speed and pull
   out gently with **S**. Allow plenty of height for recovery.
5. Watch **AoA** (angle of attack) and tap the key beside **Slip** to align the nose.
   Hold **B** for airbrakes to steepen the approach. Release before touchdown and level
   the wings. Aim for less than 2 m/s of sink.
6. On rollout, steer with **Q/E** and hold **B** to stop. **Assist** applies light wheel
   braking. Silent Flight scores the first contact.

## Black Swan

Choose **Library → Black Swan → Test on runway**. Press **R** once. Two concealed devices
draw heat from air, then from black collectors extending behind the wings. Keep them tracking
the Sun at 1 AU. Press **G** near 148 km to coast up to a hover around 200 km.

**Engineering → Hover at 200 km** starts in a stationary hover. **X** switches off lift and
gravity pulls you down. A full 2 kWh keel reserve sustains about 17 minutes of hover in eclipse.

## Ion Swan

### Meet Meridian and fly home

Choose **Library → Ion Swan → Fly round trip** or start from **Flight path** while parked in
**Test on runway**. Follow the climb to 200 km, ion burn and close pass in **Formation**.
After one unpowered orbit, Ion Swan turns, brakes and lands back on Runway 36.

Burns run at up to two simulated days per second. **Replay** uses viewing time. Pause with
**P** or take control at 1× with **X**, steering, throttle or a velocity hold.

### Insert into orbit

Choose **Library → Ion Swan → Ion flight** for a sunlit 200 km Earth hover. **Auto insert**
checks xenon, power and cooling before burning at full throttle. One second advances a
simulated day by default. At 7,788 m/s the drive and lift field switch off. The ring traces
one unpowered orbit at 1,000×, then **Orbit verified** appears and time returns to 1×.

Use **Time warp** to change pace and **P** to pause or resume. **Cut** (**X**) stops thrust
and cancels automation. For manual flight, use the throttle or **Full**, then **Verify orbit**
after cutoff. This trial assumes continuous sunlight and no drag. The camera and clouds
move more slowly during time warp.

## Heat sources and storage

Pair a **Contraentropic Device** with parts from **Power**. Fit a radiator for long flights.

- **Solar thermal panels.** Try two on a capsule. Each standard 20 m² collector absorbs 95%
  of incident sunlight. At 2 AU they collect a quarter of the heat at 1 AU. In **Systems**,
  deploy and track the Sun, lock panels to the ship, stow them, simulate an eclipse or change
  Sun distance. The separate **Solar array** supplies electricity directly.
- **Nuclear Thermal Reactor.** A standard reactor supplies 150 kW of heat even in darkness.
  Fit a radiator. Use **Systems** to adjust output or make an emergency stop. Unused heat
  warms the hull. The reactor trips at 90% heat. Cool to 50% or below and choose **Restart**.
- **Thermal Battery.** A standard battery starts empty, stores 90% of incoming heat up to
  12 kWh and transfers up to 150 kW each way. Lower **Field** to store more. If Field or
  Hover keeps drawing heat, use **Systems → Hold charge** to fill the reserve and
  **Allow discharge** to use it.

## Heat recovery

Compare **Engineering → Full throttle** with **Systems → Heat recovery** in flight. A
half-size methalox engine burns 15.24 kg/s at full throttle, leaving 53.46 MW of heat in
walls and hot gas after powering the jet. **Engine recovered** adds direct device draw
and net heat stored in the Thermal Battery. The battery can charge with Field off.
Charging losses warm the hull. Unused gas escapes with the exhaust.

Raise **Field** or add devices to draw more heat. A device takes engine wall and reentry
heat first, then equipment heat from RCS, fission reactors and powered blocks. Only reentry
and equipment have an 80% collection limit. Electrical loads need starting power. Even in
vacuum, cooling a hot hull takes priority over tapping hot gas. **Systems → Bypass recovery**
stops collection and hull draw. **Resume recovery** restores both.

The simulator subtracts jet kinetic energy from 10.02 MJ/kg for methalox including oxygen,
or 43 MJ/kg for kerosene with 50 kg of air per kg of fuel. Nuclear thermal and fusion drives
send 90% of their input into the jet. Ion drives contribute only electrical waste heat.

## Gravity

**Field** controls heat conversion. Stored heat covers shortfalls. The device converts 40%
to electricity even in zero gravity. At standard Earth gravity (9.80665 m/s²), each watt of
absorbed heat gives 1 N of lift. Lift scales with local gravity and acts through the center
of mass opposite gravity. In Earth tests this reduces inward acceleration and raises the orbit.

Choose **Library → Black Swan → Test in orbit → Systems → Test gravity**. Raise **Field** and
compare local Earth gravity, Moon, asteroid, deep space and zero gravity. The presets change
gravity alone. At constant heat and mass, weaker gravity gives less lift and the same
percentage of weight relief until gravity reaches zero, where lift stops. With a fixed
nonzero gravity preset, Flight path projects the next ten minutes.
