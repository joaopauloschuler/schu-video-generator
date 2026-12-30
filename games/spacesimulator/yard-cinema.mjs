import { download, el } from './yard-ui.mjs';
import { flightTape } from './yard-replay.mjs';
import { movieFormat, startMovie } from './yard-movie.mjs';
import { VIEW_NAMES } from './yard-camera.mjs';
import { flightReport } from './yard-hud.mjs';
import { flightPath } from './yard-trajectory.mjs';
import { drawFlightPath } from './yard-path-map.mjs';

const TURN_SECONDS = 12;
const unavailable = 'Video recording is unavailable in this browser. Save a PNG instead.';

/** Use the paused scene for the entire clip, including camera changes and stills. */
export function installCinema(yard,deck) {
  const dialog = el('cinemaDialog'), screen = el('cinemaScreen');
  const context = screen.getContext('2d',{alpha:false});
  const view = el('cinemaView'), aspect = el('cinemaAspect'), seek = el('cinemaSeek');
  const play = el('cinemaPlay'), photo = el('cinemaPNG'), save = el('cinemaExport');
  const status = el('cinemaStatus'), format = movieFormat(screen);
  let tape, session, turn, name, position, duration, animation, movie;

  deck.addEventListener('start',e => {
    tape = e.detail.options.replay===false ? null : flightTape(e.detail);
    el('flightCinema').hidden = !tape;
  });
  deck.addEventListener('frame',() => tape?.record());
  deck.addEventListener('exit',() => {
    if (dialog.open) dialog.close();
    tape = null;
  });

  function message(text,error=false) {
    status.textContent = text;
    status.className = error ? 'error' : '';
  }

  function refresh() {
    view.disabled = aspect.disabled = photo.disabled = !!movie;
    play.disabled = seek.disabled = !!movie || !duration;
    play.textContent = animation ? 'Pause' : 'Play';
    save.disabled = !format || duration<.2;
    save.textContent = movie ? 'Cancel' : 'Export '+(format?.includes('mp4') ? 'MP4' : format ? 'WebM' : 'movie');
  }

  function stop() {
    cancelAnimationFrame(animation);
    animation = null;
    movie?.cancel();
    movie = null;
    refresh();
  }

  function render(seconds) {
    position = seconds;
    seek.value = seconds;
    el('cinemaTime').textContent = seconds.toFixed(1)+' / '+duration.toFixed(1)+' s';
    if (session) {
      const frame = tape.at(seconds);
      if (view.value==='map') {
        const f = frame.flight;
        drawFlightPath(screen,flightPath(f,flightReport(f)),{output:true});
        movie?.frame();
        return;
      }
      session.scenery?.replay(frame.flight,frame.scenery);
      session.view.draw(frame.flight,frame.input,frame.nearby,{
        output:screen,view:view.value,selected:frame.selected,top:0,bottom:0,
      });
    } else turn(2*Math.PI*seconds/duration,view.value==='high');
    // Copy synchronously before WebGL clears its drawing buffer.
    context.drawImage(yard.canvas,0,0);
    movie?.frame();
  }

  function resize() {
    const tall = aspect.value==='tall';
    screen.width = tall ? 720 : 1280;
    screen.height = tall ? 1280 : 720;
    yard.h.renderer.setDrawingBufferSize(screen.width,screen.height,1);
    render(position);
  }

  function open() {
    session = deck.active;
    if (session) {
      session.pause();
      tape.record(true);
      session.reviewing = true;
      session.view.resetReplay?.();
    } else {
      yard.setActive(false);
      turn = yard.h.turntable(screen);
    }
    duration = session ? tape.duration : TURN_SECONDS;
    position = session ? duration : 0;
    name = (session?.flight.blueprint ?? yard.bp).name+(session ? '-flight' : '-studio');
    const cameras = !session ? ['turntable','high'] : session.view.views ?? ['expedition'];
    view.replaceChildren(...cameras.map(key => new Option(VIEW_NAMES[key] ?? key[0].toUpperCase()+key.slice(1),key)));
    if (session) view.value = session.view.view==='chase' ? 'cinematic' : session.view.view;
    seek.max = duration;
    el('cinemaTitle').textContent = session ? 'Flight replay' : 'Hangar studio';
    message(!format ? unavailable : duration<.2 ? 'Fly a little longer to record a movie. PNG is ready.' :
      (session ? 'Up to 30 s of flight · ' : 'One full orbit · ')+'Silent HD video or a PNG of this frame.');
    refresh();
    dialog.showModal();
    resize();
  }

  function animate() {
    let last, end;
    function tick(now) {
      if (!dialog.open) return;
      try {
        if (end!==undefined) {
          // Give the last frame time to encode. Some browsers buffer all
          // chunks until stop, so never wait indefinitely for the first one.
          end ??= now;
          if (now-end>=100 && (movie.hasData || now-end>=1500)) return movie.stop();
          if (now-last>=100) {
            context.drawImage(screen,0,0);
            movie.frame();
            last = now;
          }
          animation = requestAnimationFrame(tick);
          return;
        }
        last ??= now;
        const delta = Math.max(0,now-last)/1000;
        // Avoid redundant WebGL copies and keep several distinct frames
        // even when one slow draw takes longer than a short replay.
        if (movie && delta<1/30-.001) {
          animation = requestAnimationFrame(tick);
          return;
        }
        last = now;
        render(Math.min(duration,position+(movie ? Math.min(delta,duration/5) : delta)));
        if (position<duration) animation = requestAnimationFrame(tick);
        else if (movie) {
          end = null;
          message('Finishing movie…');
          animation = requestAnimationFrame(tick);
        } else stop();
      } catch {
        stop();
        message('Playback interrupted. Try another camera.',true);
      }
    }
    animation = requestAnimationFrame(tick);
    refresh();
  }

  function finished(blob) {
    movie = null;
    stop();
    if (!blob) return message('The browser could not record this movie. Save a PNG instead.',true);
    download(blob,name,blob.type.includes('mp4') ? 'mp4' : 'webm');
    message('Downloading movie · '+(blob.size/1000000).toFixed(1)+' MB');
  }

  el('yardCinema').onclick = el('flightCinema').onclick = open;
  seek.oninput = () => { stop(); render(seek.valueAsNumber); };
  view.onchange = () => render(position);
  aspect.onchange = resize;
  play.onclick = () => {
    if (animation) return stop();
    if (position===duration) render(0);
    animate();
  };
  photo.onclick = () => {
    const filename = name+'-'+position.toFixed(2).replace('.','-');
    screen.toBlob(blob => {
      if (blob) download(blob,filename,'png');
      else message('Unable to save this image.',true);
    });
  };
  save.onclick = () => {
    const cancelling = !!movie;
    stop();
    if (cancelling) return message('Export canceled.');
    try {
      movie = startMovie(screen,format,finished);
      render(0);
      message('Recording in real time. Keep this tab visible.');
      animate();
    } catch {
      stop();
      message(unavailable,true);
    }
  };
  dialog.onclose = () => {
    stop();
    if (session) session.reviewing = false;
    else yard.setActive(true);
    session = turn = null;
  };
  document.addEventListener('visibilitychange',() => {
    if (!dialog.open || !document.hidden) return;
    if (movie) message('Recording interrupted. Keep this tab visible during export.',true);
    stop();
  });
}
