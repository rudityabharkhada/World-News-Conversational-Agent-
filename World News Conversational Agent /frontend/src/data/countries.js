export const COUNTRIES = [
  { code: '', name: 'World', lat: 0, lng: 0 },
  { code: 'in', name: 'India', lat: 20.5937, lng: 78.9629 },
  { code: 'us', name: 'United States', lat: 37.0902, lng: -95.7129 },
  { code: 'gb', name: 'United Kingdom', lat: 55.3781, lng: -3.4360 },
  { code: 'ca', name: 'Canada', lat: 56.1304, lng: -106.3468 },
  { code: 'au', name: 'Australia', lat: -25.2744, lng: 133.7751 },
  { code: 'fr', name: 'France', lat: 46.2276, lng: 2.2137 },
  { code: 'de', name: 'Germany', lat: 51.1657, lng: 10.4515 },
  { code: 'jp', name: 'Japan', lat: 36.2048, lng: 138.2529 },
  { code: 'ir', name: 'Iran', lat: 32.4279, lng: 53.6880 },
  { code: 'ae', name: 'United Arab Emirates', lat: 23.4241, lng: 53.8478 },
  { code: 'cn', name: 'China', lat: 35.8617, lng: 104.1954 },
  { code: 'ru', name: 'Russia', lat: 61.5240, lng: 105.3188 },
  { code: 'br', name: 'Brazil', lat: -14.2350, lng: -51.9253 },
  { code: 'sg', name: 'Singapore', lat: 1.3521, lng: 103.8198 }
];

export const COUNTRY_MARKERS = COUNTRIES.filter((country) => country.code);

export const TOPICS = [
  'Business',
  'Crime',
  'Domestic',
  'Education',
  'Entertainment',
  'Environment',
  'Food',
  'Finance',
  'Health',
  'Lifestyle',
  'Politics',
  'Science',
  'Sports',
  'Technology',
  'Top',
  'Tourism',
  'World'
];

export const SUMMARY_STYLES = ['Simple', 'Detailed', 'Bullet-Point'];

export const LIMITS = [5, 6, 7, 8, 9, 10];

function toRadians(value) {
  return (value * Math.PI) / 180;
}

function distanceKm(lat1, lng1, lat2, lng2) {
  const earthRadiusKm = 6371;

  const dLat = toRadians(lat2 - lat1);
  const dLng = toRadians(lng2 - lng1);

  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(toRadians(lat1)) *
      Math.cos(toRadians(lat2)) *
      Math.sin(dLng / 2) *
      Math.sin(dLng / 2);

  const c = 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1 - a));

  return earthRadiusKm * c;
}

export function findNearestCountry(lat, lng) {
  let nearest = COUNTRY_MARKERS[0];
  let nearestDistance = Number.POSITIVE_INFINITY;

  for (const country of COUNTRY_MARKERS) {
    const currentDistance = distanceKm(lat, lng, country.lat, country.lng);

    if (currentDistance < nearestDistance) {
      nearest = country;
      nearestDistance = currentDistance;
    }
  }

  return {
    ...nearest,
    clickedLat: lat,
    clickedLng: lng,
    distanceKm: Math.round(nearestDistance)
  };
}