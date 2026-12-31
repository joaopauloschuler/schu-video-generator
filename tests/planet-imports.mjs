import {registerHooks} from "node:module";
import {readFileSync} from "node:fs";

// Exercise the actual game import map, including the lander's bundled Three addon.
const page = new URL("../games/spacesimulator/mars-explorer.html", import.meta.url);
const {imports} = JSON.parse(readFileSync(page, "utf8").split('<script type="importmap">')[1].split("</script>")[0]);
export const planetImports = () => registerHooks({resolve(name, context, next) {
  const prefix = Object.keys(imports).find(key => key.endsWith("/") && name.startsWith(key));
  const file = imports[name] ?? (prefix && imports[prefix] + name.slice(prefix.length));
  return file ? {shortCircuit: true, url: new URL(file, page).href} : next(name,context);
}});
