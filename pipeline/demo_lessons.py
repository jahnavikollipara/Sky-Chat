"""Curated demo lessons used for instant preview and offline fallback."""

BINARY_SEARCH_ARRAY = [3, 7, 11, 15, 19, 23, 31, 38, 42]

DEMO_LESSONS = {
    "binary-search": {
        "title": "Binary search: find 38",
        "topic": "Algorithms",
        "summary": "Step-by-step trace showing how binary search halves a sorted array to locate 38 in logarithmic time.",
        "scenes": [
            {
                "say": "Binary search finds a value in a sorted list. Let us look for 38.",
                "layout": "array",
                "items": BINARY_SEARCH_ARRAY,
                "active": [0, 8],
                "marks": {},
                "formula": "target = 38, n = 9",
            },
            {
                "say": "Low is the first position, high is the last, and mid is halfway. The middle value is 19.",
                "layout": "array",
                "items": BINARY_SEARCH_ARRAY,
                "active": [0, 8],
                "marks": {"0": "low", "4": "mid", "8": "high"},
                "formula": "mid = (0 + 8) // 2 = 4  →  A[4] = 19",
            },
            {
                "say": "38 is bigger than 19, so we drop the left half. The new middle value is 31.",
                "layout": "array",
                "items": BINARY_SEARCH_ARRAY,
                "active": [5, 8],
                "marks": {"5": "low", "6": "mid", "8": "high"},
                "formula": "38 > 19  →  low = mid + 1 = 5, mid = 6",
            },
            {
                "say": "38 is bigger than 31, so we drop the left side again. The middle value is now 38. Found it!",
                "layout": "array",
                "items": BINARY_SEARCH_ARRAY,
                "active": [7, 8],
                "marks": {"7": "mid", "8": "high"},
                "formula": "38 > 31  →  low = 7, mid = 7  →  A[7] = 38 ✓",
            },
            {
                "say": "Each step halves the search space, so binary search runs in O(log n) time. The list must be sorted.",
                "layout": "bars",
                "items": ["9", "4", "2", "1"],
                "active": [0, 3],
                "marks": {"0": "Start", "1": "Step 1", "2": "Step 2", "3": "Found"},
                "formula": "Time: O(log n)  |  Space: O(1)",
            },
        ],
    },
    "bubble-sort": {
        "title": "Bubble sort: sort [5, 2, 4, 1]",
        "topic": "Algorithms",
        "summary": "See how adjacent elements are compared and swapped until the largest values bubble to the end.",
        "scenes": [
            {
                "say": "Bubble sort walks through a list and swaps neighboring items that are out of order.",
                "layout": "array",
                "items": [5, 2, 4, 1],
                "active": [0, 3],
                "marks": {"0": "compare", "1": "compare"},
                "formula": "5 > 2  →  swap",
            },
            {
                "say": "After swapping 5 and 2, we compare 5 with 4 and swap again so 5 keeps moving right.",
                "layout": "array",
                "items": [2, 5, 4, 1],
                "active": [0, 3],
                "marks": {"1": "compare", "2": "compare"},
                "formula": "5 > 4  →  swap",
            },
            {
                "say": "Next we compare 5 and 1 and swap. Now the largest value, 5, is locked in its final spot.",
                "layout": "array",
                "items": [2, 4, 1, 5],
                "active": [0, 2],
                "marks": {"3": "sorted"},
                "formula": "Pass 1 complete",
            },
            {
                "say": "In pass two, 4 swaps past 1 to settle right before 5.",
                "layout": "array",
                "items": [2, 1, 4, 5],
                "active": [0, 1],
                "marks": {"2": "sorted", "3": "sorted"},
                "formula": "Pass 2 complete",
            },
            {
                "say": "Finally, 2 and 1 swap. Every element is now in ascending order.",
                "layout": "array",
                "items": [1, 2, 4, 5],
                "active": [0, 3],
                "marks": {"0": "done", "1": "done", "2": "done", "3": "done"},
                "formula": "Time: O(n²)  |  In-place: yes",
            },
        ],
    },
    "how-clouds-form": {
        "title": "How clouds form",
        "topic": "Science",
        "summary": "Trace water vapor rising, cooling, condensing around tiny particles, and growing into visible clouds.",
        "scenes": [
            {
                "say": "Sunlight warms lakes, rivers, and oceans, turning liquid water into invisible water vapor.",
                "layout": "flow",
                "items": ["Sunlight", "Warm Water", "Evaporation", "Vapor"],
                "active": [0, 3],
                "marks": {"2": "step 1"},
                "formula": "Liquid H₂O + heat → Gas H₂O",
            },
            {
                "say": "Warm, moist air is lighter than cool air, so it rises higher into the atmosphere.",
                "layout": "flow",
                "items": ["Warm Air", "Rises Up", "Expands", "Cools Down"],
                "active": [0, 3],
                "marks": {"1": "convection"},
                "formula": "Higher altitude → lower temperature",
            },
            {
                "say": "When the air cools to its dew point, vapor condenses onto microscopic dust and salt particles.",
                "layout": "flow",
                "items": ["Cool Vapor", "Dust Nuclei", "Droplets", "Cloud"],
                "active": [1, 3],
                "marks": {"2": "condenses"},
                "formula": "Dew point reached → tiny droplets form",
            },
            {
                "say": "Billions of tiny droplets or ice crystals scatter sunlight, creating the white clouds we see.",
                "layout": "concept",
                "items": ["Sunlight", "Scatters", "White Cloud", "Rain?"],
                "active": [0, 2],
                "marks": {"2": "visible"},
                "formula": "Droplets grow heavy → precipitation",
            },
        ],
    },
    "stack-vs-queue": {
        "title": "Stack vs Queue",
        "topic": "Data Structures",
        "summary": "Compare Last-In First-Out stacks with First-In First-Out queues using clear visual operations.",
        "scenes": [
            {
                "say": "Stacks and queues both store sequences of items, but they disagree on which item leaves first.",
                "layout": "concept",
                "items": ["Stack (LIFO)", "vs", "Queue (FIFO)"],
                "active": [0, 2],
                "marks": {"0": "Last In", "2": "First In"},
                "formula": "Order matters when removing items",
            },
            {
                "say": "A stack works like a pile of plates. You push onto the top and pop from the top.",
                "layout": "array",
                "items": ["A", "B", "C", "D"],
                "active": [0, 3],
                "marks": {"3": "top (pop)"},
                "formula": "LIFO: push(D) → pop() returns D",
            },
            {
                "say": "A queue works like a ticket line. New items join at the back, and the front leaves first.",
                "layout": "flow",
                "items": ["A", "B", "C", "D"],
                "active": [0, 3],
                "marks": {"0": "front (out)", "3": "back (in)"},
                "formula": "FIFO: enqueue(D) → dequeue() returns A",
            },
            {
                "say": "Use stacks for undo history and function calls. Use queues for print jobs and task scheduling.",
                "layout": "concept",
                "items": ["Undo", "Calls", "Print Jobs", "Task Queue"],
                "active": [0, 3],
                "marks": {"0": "stack", "1": "stack", "2": "queue", "3": "queue"},
                "formula": "All operations run in O(1) time",
            },
        ],
    },
}


def find_demo_lesson(query: str) -> dict | None:
    q = query.lower()
    if "binary" in q and "search" in q:
        return DEMO_LESSONS["binary-search"]
    if "bubble" in q and "sort" in q:
        return DEMO_LESSONS["bubble-sort"]
    if "cloud" in q:
        return DEMO_LESSONS["how-clouds-form"]
    if "stack" in q or "queue" in q:
        return DEMO_LESSONS["stack-vs-queue"]
    return None
