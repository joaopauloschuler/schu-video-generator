// Atmospheric destinations and entry sites, independent of the globe renderer.
function giant(name, gravity, temperatureK, scaleKm, windMS, hue, shadow, sites) {
  return Object.freeze({
    id:name.toLowerCase(),name,gravity,temperatureK,windMS,hue,shadow,
    scaleHeight: 1000*scaleKm,
    sites: sites.map(([name,lat,lon,icon],i) => ({id:'belt-'+i,name,lat,lon,icon})),
  });
}

export const GIANT_SITES = Object.freeze([
  giant("Jupiter",24.79,165,27,129,0xff8852,0x694153,[
    ["Red storm belt",-22,38,"gale"],["Equatorial zone",2,162,"dunes"],["Northern ovals",41,-50,"sea"]]),
  giant("Saturn",10.44,134,54,322,0xffcb79,0x614064,[
    ["Ringside",28,-55,"gale"],["Southern jet",-35,82,"sea"],["Polar vortex",78,-14,"ice"]]),
  giant("Uranus",8.69,76,27,-186,0x74f8ec,0x20516b,[
    ["Methane veil",-32,75,"ice"],["Dawn band",9,162,"rays"],["Polar haze",69,-117,"dunes"]]),
  giant("Neptune",11.15,72,20,-420,0x6e99ff,0x251f64,[
    ["Dark storm belt",-25,32,"gale"],["Supersonic jet",6,-93,"sea"],["South polar clouds",-68,159,"ice"]]),
]);
