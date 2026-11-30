export const ACTIVITY_GROUPS = [
    "Landscape",
    "People",
    "City",
    "Nature and trails",
    "Night sky",
];
export const ACTIVITIES = [
    {
        id: "coastal-sunset",
        label: "Coastal sunset",
        description: "Clean light, open horizon, and foreground texture.",
        intent: "sunset landscape near the coast with foreground texture",
        shotType: "landscape",
        group: "Landscape",
        keywords: ["sunset", "coast", "beach", "landscape", "golden", "sea", "ocean"],
    },
    {
        id: "viewpoint",
        label: "Scenic viewpoint",
        description: "High-value overlook for broad landscape compositions.",
        intent: "scenic viewpoint for landscape photography with good visibility",
        shotType: "landscape",
        group: "Landscape",
        keywords: ["viewpoint", "overlook", "landscape", "mountain", "visibility", "general", "scenic"],
    },
    {
        id: "waterfront",
        label: "Waterfront",
        description: "Reflections, water texture, and open light.",
        intent: "waterfront landscape photography location with reflections and open light",
        shotType: "landscape",
        group: "Landscape",
        keywords: ["water", "waterfront", "reflection", "landscape", "lake", "river"],
    },
    {
        id: "quiet-portrait",
        label: "Quiet portrait",
        description: "Soft light, shade, and easy access for people photos.",
        intent: "quiet portrait location with soft light shade and easy access",
        shotType: "portrait",
        group: "People",
        keywords: ["portrait", "people", "soft", "shade", "headshot"],
    },
    {
        id: "romantic-couples",
        label: "Couples shoot",
        description: "Low-friction location for romantic or engagement photos.",
        intent: "romantic couple portrait location with soft light and low crowds",
        shotType: "portrait",
        group: "People",
        keywords: ["romantic", "couple", "engagement", "wedding", "portrait"],
    },
    {
        id: "beach-portraits",
        label: "Beach portraits",
        description: "Coastal portrait spot with soft light and simple access.",
        intent: "beach portrait location with soft light and easy access",
        shotType: "portrait",
        group: "People",
        keywords: ["beach", "portrait", "coast", "soft", "family"],
    },
    {
        id: "blue-hour-skyline",
        label: "Blue-hour skyline",
        description: "Urban viewpoint with lines, lights, and twilight color.",
        intent: "urban blue hour viewpoint with strong lines and city lights",
        shotType: "urban",
        group: "City",
        keywords: ["blue hour", "skyline", "urban", "city", "twilight", "night"],
    },
    {
        id: "street-photography",
        label: "Street photography",
        description: "Walkable urban area with texture and public activity.",
        intent: "urban street photography location with texture and public activity",
        shotType: "urban",
        group: "City",
        keywords: ["street", "urban", "city", "walk", "documentary"],
    },
    {
        id: "architecture",
        label: "Architecture",
        description: "Buildings, geometry, and clean urban compositions.",
        intent: "urban architecture photography location with strong geometry",
        shotType: "urban",
        group: "City",
        keywords: ["architecture", "building", "urban", "lines", "geometry"],
    },
    {
        id: "wildlife",
        label: "Wildlife",
        description: "Nature reserve, park, or quiet habitat with low disturbance.",
        intent: "wildlife photography nature reserve or quiet park with low disturbance",
        shotType: "wildlife",
        group: "Nature and trails",
        keywords: ["wildlife", "animal", "nature", "reserve", "park"],
    },
    {
        id: "birding",
        label: "Birding",
        description: "Water, reserve, or green space with open sightlines.",
        intent: "bird photography location near water nature reserve or open park",
        shotType: "wildlife",
        group: "Nature and trails",
        keywords: ["bird", "birding", "wildlife", "water", "reserve"],
    },
    {
        id: "morning-trail",
        label: "Morning trail",
        description: "Short hike with visibility and a scenic payoff.",
        intent: "short morning hiking trail with good visibility and scenic viewpoint",
        shotType: "hiking",
        group: "Nature and trails",
        keywords: ["hike", "trail", "morning", "viewpoint", "outdoor", "sunrise"],
    },
    {
        id: "park-walk",
        label: "Park walk",
        description: "Easy outdoor route for casual scouting and photos.",
        intent: "easy park walk with good light and low access friction",
        shotType: "hiking",
        group: "Nature and trails",
        keywords: ["park", "walk", "easy", "casual", "outdoor"],
    },
    {
        id: "astro",
        label: "Night sky",
        description: "Dark, elevated, or open areas for stars and night scenes.",
        intent: "night sky astro photography viewpoint away from bright city lights",
        shotType: "astro",
        group: "Night sky",
        keywords: ["astro", "stars", "night", "dark", "milky way"],
    },
];
export function activityForIntent(intent) {
    return ACTIVITIES.find((activity) => activity.intent === intent);
}
export function matchActivities(query) {
    const needle = query.trim().toLowerCase();
    if (needle === "")
        return [...ACTIVITIES];
    const scored = ACTIVITIES.map((activity) => {
        const label = activity.label.toLowerCase();
        let rank = null;
        if (label.startsWith(needle))
            rank = 0;
        else if (label.split(/[\s-]+/).some((word) => word.startsWith(needle)))
            rank = 1;
        else if (activity.keywords.some((keyword) => keyword.startsWith(needle)))
            rank = 2;
        else if (`${activity.group} ${activity.description} ${activity.keywords.join(" ")}`
            .toLowerCase()
            .includes(needle))
            rank = 3;
        return { activity, rank };
    });
    return scored
        .filter((entry) => entry.rank !== null)
        .sort((left, right) => left.rank - right.rank)
        .map((entry) => entry.activity);
}
