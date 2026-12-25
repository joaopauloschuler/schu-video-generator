import { chartContext } from './orbit-map.mjs';
import { ALERT, GOLD, ICE, MINT, label, transferScale } from './transfer-chart.mjs';
import { drawEuropaTransferMap as drawRoute } from './europa-transfer-map.mjs';
import { titanTransferCoast } from './titan-transfer.mjs';

/** Reuse the guided-coast and flyby charts. The ice and haze gauges overlay the chase view. */
export function drawTitanTransferMap(canvas, f, view, plan) {
  if (titanTransferCoast(f) || plan.body) {
    const plot = drawRoute(canvas, f, view, plan);
    if (plot.saturn) plot.saturn.radius *= 0.72; // Leave room for the rings.
    return plot;
  }
  const { ctx } = chartContext(canvas, view);
  const height = Math.max(1, view.up + view.down);
  const width = Math.max(1, Math.min(380, 1.65 * Math.min(view.left, view.right)));
  const font = Math.max(10, Math.min(15, width / 24, height / 14));
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.translate(0, -height / 2 + font * 2.8);
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillStyle = '#041323b5';
  ctx.fillRect(-width / 2 - 12, -font * 2.7, width + 24, font * 3.75);
  if (f.stage === 'cassiniPass') {
    transferScale(ctx, 'CASSINI DIVISION', width, font, { offset: f.ringOffset / 3, range: 7 / 3 });
  } else if (f.stage === 'titanCanopy') {
    transferScale(ctx, 'DRIFT  ·  ' + Math.round(f.titanOffset) + ' M', width, font,
      { offset: f.titanOffset / 15, range: 12 });
  } else {
    const color = plan.ready ? MINT : plan.heat > 0.9 ? ALERT : GOLD;
    const caption = plan.ready ? 'DEPLOY  ·  ' + plan.secondsLeft.toFixed(1) + ' S' : 'HEAT SHIELD';
    label(ctx, 0, -font * 1.55, caption, color, font);
    ctx.fillStyle = ICE + '72';
    ctx.fillRect(-width / 2, -3, width, 6);
    ctx.fillStyle = color;
    const fraction = plan.ready ? plan.secondsLeft / 4 : plan.heat;
    ctx.fillRect(-width / 2, -3, width * Math.min(1, Math.max(0, fraction)), 6);
  }
  ctx.restore();
}
