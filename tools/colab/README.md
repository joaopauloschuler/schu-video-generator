# tools/colab: Colab sessions for vidgen and the LTX cookbook

`setup_session.py` sets up a Colab GPU session in one command: vidgen (for `vidgen remote`) and the
models of [`docs/COOKBOOK-LTX-ON-COLAB.md`](../../docs/COOKBOOK-LTX-ON-COLAB.md);
the other scripts are hand tools for looking into the VM (the cookbook uses vidgen commands only).

## Set up a session

```
python tools/colab/setup_session.py NAME [--gpu L4|CPU] [--high-mem] [--no-image] [--latest] [--no-comfy-compiler] [--reserve-vram GB] [--no-vidgen | --vidgen-only] [--via exec]
```

Runs on your machine: Python 3.10+, standard library only (Windows too), and the `colab` CLI
installed and logged in (`colab usage` prints the balance). It:

1. reuses the session `NAME` when `colab sessions` lists it, or else runs `colab new -s NAME --gpu L4`
   (`--gpu` picks another; `--gpu CPU` a CPU runtime, with `--vidgen-only`; `--high-mem` a high-RAM
   shape, ignored on an L4), trying 4 times a minute apart when there is no capacity (HTTP 503);
2. creates the key `~/.ssh/colab_ed25519` when missing and checks that SSH to the session works;
3. runs `vm_state.py` on the VM to see what is done, and skips it;
4. uploads `vm_state.py`, `hf_download.sh`, `setup.sh` and `setup_image.sh`, starts the missing setups detached
   (`setsid nohup`), checks on the VM that each one runs, and polls their logs every 10 s,
   printing the `###` milestone lines;
5. starts ComfyUI unless it answers on 127.0.0.1:8188 (VM), and waits for it, installing this
   checkout's vidgen meanwhile unless the VM's marker holds its code hash (below); a ComfyUI that
   runs is restarted when its model compiler setting differs from the one asked for (below) or when
   `setup.sh` ran while it was running (new nodes load at start);
6. prints the session, GPU, what was installed or reused, whether ComfyUI's model compiler is on or
   off, the Ingredients IC-LoRA (and whether ComfyUI lists it) and the routing node, the elapsed
   time, the session's rate (`rate:` L4 1.94, G4 11.2 compute units an hour, with the
   `videogen.comfyui.units_per_hour` to set; another GPU: check `colab usage`) and the next commands.

With `--via exec` it uses the exec route (below): `start_setup.py` / `start_comfy.py`, polls every 30 s.
That route never restarts ComfyUI (it prints a note when it should) and refuses `--no-comfy-compiler` and `--reserve-vram`.

**The model compiler.** ComfyUI 0.46 compiles the model by default; with it on, the node
`LTX Multi IC-LoRA` (class `LTXMultiICLoRA`) stalls at step 0. `--no-comfy-compiler` starts ComfyUI
with `--disable-comfy-compiler`; without the option it starts with the compiler on.
`--reserve-vram N` adds `--disable-dynamic-vram --reserve-vram N` (GB kept free; an L4 needs 10 for
sheet clips, below). On a session whose ComfyUI runs with other flags than the asked-for ones, the
script stops it by its PID and its `nvidia-smi` sampler's (from colab_vm's `state`; SIGTERM, up to
30 s, then SIGKILL; never `pkill -f`) and starts it with the asked-for flags, so a re-run switches
it either way; a job running on it is lost. The running ComfyUI's flags are read from
`/proc` on the VM: `vidgen.colab.comfy_args(colab)` returns the arguments after `main.py` (None when
none runs), `vidgen.colab.comfy_compiler_off(colab)` whether `--disable-comfy-compiler` is among them.

**On an L4** (22.5 GB): `python tools/colab/setup_session.py NAME --gpu L4 --no-comfy-compiler
--reserve-vram 10`. Then sheet clips of 97 frames (4 s at 24 fps, or 8 s with `fps: 12`) complete:
measured peak 19.2 GB, about 26 s a sampling step, the text step on the CPU about 150 s (L4-FIT.md,
2026-11-26). Without the two VRAM flags the first sampling step ran out of memory; with
`--reserve-vram 8` the second. A G4 needs none of this. Render web scenes there with
`VIDGEN_WEBGL=swiftshader vidgen remote NAME ...`: the L4's GPU WebGL left black holes in gilded parts (2026-11-26).

| part | script, log | what it installs |
|---|---|---|
| ComfyUI + LTX-2.3 | `setup.sh`, `/content/setup.log`, `/content/download.log` | ComfyUI and five custom nodes at the tested commits (`--latest`: their newest, `PIN=0`; `comfyui-hrnodes` gives `LTX Multi IC-LoRA`), their requirements without touching Colab's torch, the LTX-2.3 GGUF, VAEs, connectors, the Union-Control and Ingredients IC-LoRAs, Gemma and the RIFE 4.26 frame interpolation weights for 12 fps shots (~35 GB) |
| image models (skip with `--no-image`) | `setup_image.sh`, `/content/setup_image.log` | Qwen-Image-Edit-2511 GGUF + Lightning LoRA + text encoder + VAE, Z-Image-Turbo + Fun ControlNet (~50 GB); runs beside `setup.sh` |
| ComfyUI server | `setsid nohup` over SSH (exec route: `start_comfy.py`), `/content/comfy.log` | `main.py --listen 127.0.0.1 --port 8188` (`--no-comfy-compiler`: plus `--disable-comfy-compiler`; `--reserve-vram N`: plus `--disable-dynamic-vram --reserve-vram N`), and `nvidia-smi` into `/content/vram.csv` |
| vidgen (skip with `--no-vidgen`; `--vidgen-only` skips the rows above) | `setup_vidgen.sh`, `/content/setup_vidgen.log` | once: apt `ffmpeg`, LaTeX (`texlive-latex-extra`, `dvisvgm`), cairo/pango, `espeak-ng`, Playwright's Chromium with its libraries; each time the code changes: `src/vidgen` of the working tree (uncommitted changes too, uploaded as `/content/vidgen-src.tar.gz`, nothing from GitHub) installed with its dependencies into `/content/vidgen-venv` (a venv that sees Colab's torch without changing it), linked as `/usr/local/bin/vidgen`; WebGL on the GPU (below) |

**WebGL on the GPU.** Colab ships the NVIDIA libraries in `/usr/lib64-nvidia` but not their vendor
files, so Chromium falls back to SwiftShader. `setup_vidgen.sh` writes
`/etc/vulkan/icd.d/nvidia_icd.json` and `/etc/glvnd/egl_vendor.d/10_nvidia.json`, starts Chromium
with `VIDGEN_WEBGL=gpu` (flags `--use-angle=vulkan --enable-features=Vulkan --ignore-gpu-blocklist`)
and, when the WebGL renderer names NVIDIA, writes `VIDGEN_WEBGL=gpu` (and `LD_LIBRARY_PATH`) into
`/content/vidgen.env`, which `vidgen remote` adds to its runs; the log shows
`### WebGL: ANGLE (NVIDIA, Vulkan 1.4.312 (NVIDIA NVIDIA L4 ...))`. Without a GPU or when the check
fails, the file is not written and WebGL stays on SwiftShader. `VIDGEN_WEBGL=gpu` is part of the
`3d`/`web` cache key and recorded in each scene's render, so GPU frames are their own build: a scene
rendered with one backend is drawn again with the other. `vidgen remote` passes this computer's `VIDGEN_WEBGL`
(e.g. `swiftshader`) to the run, over the file's.

The cookbook's section 6.4 lists the repos, files and commits.

**Downloads.** `setup.sh` and `setup_image.sh` source `hf_download.sh`: `ensure_hf` installs the
`hf` CLI and `hf_xet` only when one is missing, under `flock /content/.vidgen_hf_install.lock`, so
the two scripts never run pip at once. `dl` tries each file up to 4 times (pauses of 10, 30 and 60 s;
`hf download` resumes), prints the last lines of the last try when all fail, and ends with the
milestone `DL done REPO/FILE in Ns rc=N`. When a script stops early, `setup_session.py` names the
files whose download failed.

**Done markers.** On success `setup.sh` writes `/content/.vidgen_setup_ltx_done`,
`setup_vidgen.sh` writes the code hash into `/content/.vidgen_setup_vidgen_done` (the hash of
`src/vidgen`'s files, `vidgen.colab.package_hash`; a new hash reinstalls vidgen only), and
`setup_image.sh` writes `/content/.vidgen_setup_image_done`, after `python /content/vm_state.py
ltx|image` found every file. A part also counts as done without its marker when all its files are
there (`vm_state.MODEL_FILES`, plus ComfyUI and its custom nodes for LTX-2.3); a marker with files
missing (a session set up before files were added) runs the part's script again. A part whose script
still runs is waited for, never started twice. So running the command again on a ready session
takes about 20 s, and after an error it goes on from where it stopped.

**Two routes.** `vidgen.colab.Colab` (used by `vidgen remote`, the `comfyui` provider on Colab and
this script) reaches the VM over **SSH** by default (`vidgen.colab_ssh`): `ssh` with
`colab ssh --proxy-mode` as its ProxyCommand, only the key `~/.ssh/colab_ed25519` (create it with
`ssh-keygen -t ed25519 -N "" -f ~/.ssh/colab_ed25519`), one held master per session (socket and a
per-session known_hosts file in `~/.cache/vidgen/ssh/`; `~/.ssh/config` and `~/.ssh/known_hosts`
are not used). Scripts run with `python3` on the VM, files go with `cat` over the master (SHA-256
checked); calls may run in parallel. The old route, `Colab(via="exec")`, is `colab exec` one call at
a time plus the tunnels below.

**Transfers on the exec route.** Every file between your machine and the VM goes through a
Cloudflare quick tunnel (`vidgen.colab_transfer`), never `colab upload` / `colab download`: up, your machine serves it
and the VM gets it with `curl`; down, the VM serves it (with `cloudflared` 2026.10.7, which this
script installs at `/content/bin/cloudflared` before the other parts) and your machine gets it.
Each side's tunnel opens once per command and closes when it ends. Needs `cloudflared` on your
PATH. **Security:** each tunnel serves only its own folder under a new
`secrets.token_urlsafe(32)` path, which both sides learn only through `colab exec` and which is
masked in messages; it binds to 127.0.0.1, lists nothing and answers 404 to anything else; every
file's SHA-256 is checked. A failed transfer is retried twice (a new tunnel when its address does
not resolve), then stops with an error.

**Several sessions.** Each `NAME` is its own VM; the name goes to `colab` as one argument.

**The script never stops a session**, also not after an error. Stop it yourself when you are done
(an idle L4 still bills about 1.94 compute units an hour, a G4 about 11.2: the summary's `rate:` line names
the session's, or says to check `colab usage` for another GPU); the VM's disk is gone afterwards:

```
colab stop -s NAME
colab sessions
```

## `vidgen remote NAME ARGS...`

Run from a project folder; it runs `vidgen ARGS` on session `NAME` (there is no default session):

```
python tools/colab/setup_session.py NAME --vidgen-only
cd my-project
vidgen remote NAME render
vidgen remote --exclude ltx-test NAME render --preview
```

1. checks that `colab sessions` lists `NAME`;
2. fetches the results of the project's last run on `NAME` when they never came back (step 5), and
   stops while that run is still going on;
3. syncs the project to `/content/projects/<folder name>/` with rsync over SSH: files deleted here
   are deleted there; `build/`, `output/`, `exports/`, `media/`, `--exclude DIR` top folders,
   `__pycache__`, `.git` and `.vidgen-remote` are never sent or touched there;
4. checks that the VM's vidgen hash is this computer's (else it stops and prints the
   `setup_session.py ... --vidgen-only` command) and starts `vidgen ARGS` there detached (`--json`
   added for commands that have it), log in `.vidgen-remote/run.log`; it polls the log after 2 s,
   5 s, then every 10 s, printing its lines; on failure it prints the log tail and returns the exit code;
5. after the run, also a failed one, brings back in one `.tar` the files the JSON document names and
   the files the run made or changed outside the never-sent folders. Nothing is deleted here. A
   file changed here since the run started is kept and the VM's goes to
   `.vidgen-remote/unplaced/<run id>/`; a spending ledger (`videogen-ledger*.jsonl`) gets the lines
   it lacks. If this fails, the next `vidgen remote NAME` does it first (step 2); a failed run's
   exit code stays, after a successful one the command fails;
6. rsyncs back `build/` (`--update`) without the render caches (`build/*/scenes`, `web`
   clips, `frames`, `media`, `padded`, `three_d`, `audio`, `build/music`); the web captures'
   `.json` records do come back, so inputs made on the VM count here.

Without a local `rsync` (Windows), or with `--via exec` (before `NAME`), it sends the files whose
SHA-256 the VM lacks in one `.tar` (nothing on the VM is deleted), and of `build/` only
`build/final/timings.json` comes back. On the
exec route every `colab` call on a session waits for any other vidgen call on it (a lock file in
the temp folder); a `colab exec` is cut at 30 s and retried after 3, 10, 20, 30 s. Every VM step is
safe to repeat. `setup_session.py` and the `comfyui` provider use the same helpers.

Local side: `src/vidgen/remote.py` and `src/vidgen/colab.py` (shared with `setup_session.py`),
standard library only; VM side: `src/vidgen/colab_vm.py` (run with `python3` over SSH, or `colab exec -f`).
`vidgen remote` compares the hash of the `vidgen` package it runs from, so run it from this
checkout (`pip install -e .`).

## `keepalive.py`

```
python tools/colab/keepalive.py NAME [--every 7m] [--hours 8] [--log PATH]
```

Keeps a session from being ended between experiments (Colab ended two L4 sessions in use over
SSH); the cookbook runs it beside every L4 session. Nothing starts it; run it by hand. Every `--every` it
skips when another call holds the session's lock, or when a call reached the session's kernel within
`--every` (vidgen's "last call" stamp next to the lock, touched by colab CLI calls only, or
`~/.config/colab-cli/history/NAME.jsonl`, which also sees `colab` calls made by hand). Calls over
SSH never reach the kernel and do not count. Otherwise it runs one `colab exec` (`keepalive_vm.py`:
a sum check). One line per round goes to stdout and the log (default
`~/.config/colab-cli/keepalive-NAME.log`): `skip-locked`, `skip-recent (Ns ago)`, `ok rtt=Ns`,
`wrong-sum`, `no-answer` or `gone`. It stops after `--hours`, when `colab sessions` no longer lists
the session (`gone`), or on Ctrl-C. It never creates or stops a session.

## The other scripts

Local: `check_hf.sh`, `prepare_inputs.sh`, `build_workflow.py` and `build_image_workflow.py` (vidgen's
graphs, `src/vidgen/videogen/ltx_graph.py` and `qwen_graph.py`),
`poll.sh`, `fetch_outputs.sh`, `make_compare.sh`. VM, started with `colab exec -f`: `start_bg.py`,
`start_job.py` + `run_job.py`, `make_canny.py`, `make_canny_soft.py`, `prep_image_inputs.py`,
`align_check.py`, `free_vram.py`, `object_info.py`, `object_info_image.py`. vidgen's commands do
not need them. What they are for: `check_hf.sh` checks the repos are ungated; `object_info.py` prints
the inputs of every node vidgen uses (after a node update); `free_vram.py` posts `/free` to port 8188;
`prepare_inputs.sh` trims a video to 8k+1 frames and crops it to multiples of 64; `make_compare.sh`
lays clips side by side; `align_check.py` overlays the edges of two pictures.

`build_workflow.py` writes the graph of vidgen's `ltx-2.3-union-control` workflow
(`src/vidgen/videogen/ltx_graph.py`, one copy). To run it on a shot from a project, use vidgen's
`comfyui` provider instead (`videogen: {provider: comfyui, comfyui: {colab: <session>}}`, docs/CONFIG.md).
