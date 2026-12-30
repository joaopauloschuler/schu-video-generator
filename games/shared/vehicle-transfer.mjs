/** One player, one land vehicle and an optional second seat. Games supply the parking coordinates. */
export function driver(playerId,vehicleId) {
  return {playerId,vehicleId,parked:null};
}

/** Leaving on foot and taking another seat both keep the original vehicle at its parking spot. */
export function park({playerId,vehicleId,parked},pose,nextVehicle=null) {
  return {playerId,vehicleId:nextVehicle,parked:parked??{...pose,vehicleId}};
}

export function reboard({playerId,vehicleId,parked},distance,reach) {
  if (vehicleId!==null || !parked || !(distance>=0 && distance<=reach)) return null;
  return {...parked,...driver(playerId,parked.vehicleId)};
}
