/* Read-only decorative appearance. No connection, grant, sync or book writes. Refs #432. */
(() => {
  "use strict";
  // Set to true to bring back the developer-only visual preview panel (#432).
  const SHOW_DEVELOPER_PREVIEW = false;
  const ns = "http://www.w3.org/2000/svg";
  const colors = Object.freeze({ none: "#d8b25c", notes: "#ffffff", kde: "#f7d777", both: "#ee9846" });
  const petals = ["M32 34C26 26 26 16 32 9C38 16 38 26 32 34Z", "M32 34C23 32 15 26 13 17C22 17 30 24 32 34Z",
    "M32 34C41 32 49 26 51 17C42 17 34 24 32 34Z", "M32 34C24 40 21 47 22 54C28 51 32 44 32 34Z",
    "M32 34C40 40 43 47 42 54C36 51 32 44 32 34Z"];
  const shapes = Object.freeze({
    boots: [
      { d: "M48 21L51 13L53 16L56 8L58 12L63 5L63 14L68 12L65 19L70 18L67 21", fill: "none", "data-motif-part": "fir-sprig" },
      { d: "M46 22H65Q68 22 68 25V29Q65 33 61 31Q58 35 54 32Q50 34 46 31Q43 31 43 28V25Q43 22 46 22Z", fill: "none", "data-motif-part": "fur-cuff" },
      { d: "M47 32L46 58Q46 61 49 61H70Q77 61 77 55Q77 49 70 47L65 45L64 32M47 55H75", fill: "none", "data-motif-part": "boot" },
      { d: "M25 22V18A6 6 0 0 1 37 18V30H33V18A2 2 0 0 0 29 18V22ZM33 23L37 26M25 18L29 20", fill: "none", "data-motif-part": "candy-cane" },
      { d: "M20 30H39Q42 30 42 33V37Q39 41 35 39Q31 43 27 40Q23 43 20 40Q17 40 17 37V33Q17 30 20 30Z", fill: "none", "data-motif-part": "fur-cuff" },
      { d: "M21 41L20 53L12 56Q4 59 4 65Q4 71 11 71H37Q40 71 40 68L38 41M5 65H39M33 44L34 59", fill: "none", "data-motif-part": "boot" }
    ],
    santa: [
      { d: "M18 26C20 9 35 4 47 9Q57 12 64 22M51 18Q56 18 59 24", fill: "none", "data-motif-part": "winter-hat" },
      { d: "M72 26A5 5 0 1 1 62 26A5 5 0 1 1 72 26Z", "data-motif-part": "pom-pom" },
      { d: "M16 29Q36 18 57 27Q61 30 58 34Q56 37 52 35Q38 30 22 36Q16 39 14 34Q13 31 16 29Z", fill: "none", "data-motif-part": "fur-brim" },
      { d: "M19 37Q15 42 19 48Q14 55 20 60Q19 66 27 68Q30 74 38 74Q46 76 51 69Q59 68 60 61Q66 57 61 50Q63 42 57 36", fill: "none", "data-motif-part": "beard" },
      { d: "M26 42Q29 39 32 42M43 42Q46 39 49 42M34 47Q38 45 41 47Q40 51 36 50M33 58Q38 63 43 58", fill: "none", "data-motif-part": "smile" },
      { d: "M37 52Q30 47 25 55Q31 58 37 54Q44 58 51 55Q45 47 38 52Z", "data-motif-part": "moustache" },
      { d: "M22 66Q12 68 9 75M58 66Q68 68 71 75", fill: "none", "data-motif-part": "coat" }
    ],
    "christmas-tree": [
      { d: "M40 23L25 38H32L17 52H26L9 67H71L54 52H63L48 38H55Z", fill: "none", "data-motif-part": "fir-tree" },
      { d: "M35 67V75H45V67", fill: "none", "data-motif-part": "tree-trunk" },
      { d: "M40 3L43 9L50 10L45 15L46 22L40 18L34 22L35 15L30 10L37 9Z", fill: "none", "data-motif-part": "tree-star" },
      { d: "M29 38Q41 44 52 41M23 52Q40 61 59 56", fill: "none", "data-motif-part": "tree-garland" },
      { d: "M40 32A2 2 0 1 1 36 32A2 2 0 1 1 40 32ZM39 48A2 2 0 1 1 35 48A2 2 0 1 1 39 48ZM31 61A2 2 0 1 1 27 61A2 2 0 1 1 31 61ZM52 61A2 2 0 1 1 48 61A2 2 0 1 1 52 61Z", "data-motif-part": "tree-baubles" }
    ],
    rocket: [
      { d: "M26 24L39 7L52 24Z", "data-motif-part": "paper-cap" },
      { d: "M29 25H49V47H29Z", fill: "none", "data-motif-part": "firework-body" },
      { d: "M30 29L48 37M30 37L48 45", fill: "none" },
      { d: "M39 48V74", fill: "none", "stroke-width": 2.8, "data-motif-part": "guide-stick" },
      { d: "M29 45C19 48 25 55 16 57", fill: "none", "data-motif-part": "fuse" },
      { d: "M12 53L9 50M11 58H6M14 62L12 66M19 61L22 64", fill: "none", "data-motif-part": "sparks" }
    ],
    glass: [
      { d: "M17 12H32L31 30C30 40 20 40 19 30Z", fill: "none", transform: "rotate(22 25 40)", "data-motif-part": "flute" },
      { d: "M25 39V63M16 65H34M20 27H30", fill: "none", transform: "rotate(22 25 40)" },
      { d: "M48 12H63L61 30C60 40 50 40 49 30Z", fill: "none", transform: "rotate(-22 55 40)", "data-motif-part": "flute" },
      { d: "M55 39V63M46 65H64M50 27H60", fill: "none", transform: "rotate(-22 55 40)" },
      { d: "M36 8L32 4M44 8L48 4M40 7V2", fill: "none", "data-motif-part": "clink" },
      { d: "M8 9L12 13M68 7L65 12M7 35L4 31L8 27M72 28L76 31L72 35M12 49L8 52M68 52L72 56", fill: "none", "data-motif-part": "confetti" },
      { d: "M18 3H21V6H18ZM60 2H63V5H60ZM3 18H6V21H3ZM74 16H77V19H74Z", "data-motif-part": "confetti" }
    ],
    eggs: [
      { d: "M25 14C18 14 11 33 11 43C11 60 39 60 39 43C39 33 32 14 25 14Z", fill: "none", "data-motif-part": "painted-egg" },
      { d: "M13 35L19 31L25 35L31 31L37 35M12 44C18 39 22 49 28 44S35 42 38 44", fill: "none", "data-motif-part": "egg-pattern" },
      { d: "M54 5C46 5 39 24 39 35C39 53 69 53 69 35C69 24 62 5 54 5Z", fill: "none", "data-motif-part": "painted-egg" },
      { d: "M42 24C48 20 60 29 66 24M40 34L47 30L54 34L61 30L68 34M44 43C50 39 58 47 64 43", fill: "none", "data-motif-part": "egg-pattern" },
      { d: "M5 67Q40 58 75 67M11 66L7 57M18 64L17 55M65 64L68 55M72 66L77 59", fill: "none", "data-motif-part": "spring-grass" },
      { d: "M38 63C25 49 21 61 38 65C55 51 59 63 41 65M38 65L30 74M41 65L49 73", fill: "none", "data-motif-part": "ribbon" }
    ],
    "may-lily-of-the-valley": [
      { d: "M40 69Q37 44 44 13Q46 8 49 7M43 23Q54 20 58 28M41 33Q53 31 57 40M40 44Q50 43 53 52", fill: "none", "data-motif-part": "flower-stem" },
      { d: "M56 27Q61 25 64 30L65 35Q62 33 59 36Q56 33 53 34L54 29ZM55 39Q60 37 63 42L64 47Q61 45 58 48Q55 45 52 46L53 41ZM51 51Q56 49 59 54L60 59Q57 57 54 60Q51 57 48 58L49 53Z", fill: "none", "data-motif-part": "bell-flowers" },
      { d: "M39 66Q15 57 13 25Q32 34 38 57M40 66Q63 60 69 37Q52 44 43 60M16 33Q28 47 39 66M65 44Q52 56 40 66", fill: "none", "data-motif-part": "leaves" },
      { d: "M38 64Q29 57 24 61Q22 68 38 68Q49 57 55 62Q59 68 42 68M38 68L31 76M42 68L48 75", fill: "none", "data-motif-part": "ribbon" }
    ],
    "memorial-gravestone": [
      { d: "M20 66V29C20 17 28 8 40 8S60 17 60 29V66", fill: "none", "data-motif-part": "headstone" },
      { d: "M37 24H43V34H51V40H43V54H37V40H29V34H37Z", "data-motif-part": "memorial-cross" },
      { d: "M14 66H66V73H14Z", fill: "none", "data-motif-part": "stone-base" }
    ],
    "polish-memorial-lights": [
      { d: "M13 38H35L33 67H15ZM11 34H37V39H11ZM12 67H36V72H12Z", fill: "none", "data-motif-part": "grave-lantern" },
      { d: "M24 30C17 28 18 22 22 18L25 12Q25 19 29 22Q32 28 24 30Z", fill: "none", "data-motif-part": "flame" },
      { d: "M18 43H30V63H18Z", fill: "none", "data-motif-part": "lantern-glass" },
      { d: "M46 49Q54 55 56 69M65 42Q59 55 56 69M54 60Q45 53 43 58Q46 64 54 60M58 61Q68 53 72 57Q70 64 58 61M45 72H70", fill: "none", "data-motif-part": "flower-stems" },
      { d: "M46 48Q39 46 41 41Q34 38 39 33Q39 26 46 29Q53 25 56 32Q62 36 56 41Q57 48 50 48ZM65 41Q59 39 61 34Q55 30 61 25Q61 19 66 21Q72 18 74 25Q79 29 74 34Q75 40 69 41Z", fill: "none", "data-motif-part": "memorial-flowers" }
    ],
    "pakjesavond-shoe": [
      { d: "M10 35L26 35L27 47Q29 53 37 54L45 57Q49 60 48 65Q47 69 41 69H13Q8 69 8 64Z", fill: "none", "data-motif-part": "shoe" },
      { d: "M9 63H48M16 41L23 43M17 47L25 49", fill: "none", "data-motif-part": "shoe-detail" },
      { d: "M40 21H70V47H40ZM37 15H73V22H37ZM54 15V47M56 15C42 13 42 3 49 6Q54 8 55 15C58 5 69 3 68 10Q66 15 56 15Z", fill: "none", "data-motif-part": "gift" },
      { d: "M54 52L71 55L68 72L51 69ZM57 57L66 59M56 62L65 64", fill: "none", "data-motif-part": "poem" }
    ],
    "swiss-lantern": [
      { d: "M29 18C29 6 51 6 51 18", fill: "none" },
      { d: "M20 22L40 16L60 22L56 60L40 69L24 60Z", fill: "none" },
      { d: "M20 22L40 29L60 22M40 29L40 69M24 60L40 53L56 60", fill: "none" },
      { d: "M28 32L32 33L32 40L37 42L37 47L32 45L32 52L28 51L28 44L24 42L24 37L28 39Z", fill: "none" },
      { d: "M44 49C44 44 50 41 49 36C56 44 55 49 50 51C47 52 44 51 44 49Z", fill: "none" },
      { d: "M31 70L49 70L47 74L33 74Z", fill: "none" }
    ],
    "french-rosette": [
      { d: "M27 50L17 72L29 68L34 76L40 55M53 50L63 72L51 68L46 76L40 55", fill: "none" },
      { d: "M40 7L46 11L53 10L57 16L64 19L65 26L70 32L67 39L69 45L63 50L60 57L53 58L47 63L40 60L33 63L27 58L20 57L17 50L11 45L13 39L10 32L15 26L16 19L23 16L27 10L34 11Z", fill: "none" },
      { d: "M40 15A20 20 0 1 1 40 55A20 20 0 1 1 40 15Z", fill: "none" },
      { d: "M40 23A12 12 0 1 1 40 47A12 12 0 1 1 40 23Z", fill: "none" },
      { d: "M40 28A7 7 0 1 1 40 42A7 7 0 1 1 40 28Z" }
    ],
    "italian-ballot": [
      { d: "M13 35H67L71 67H9ZM13 35L21 28H59L67 35M23 40H57M9 67H71", fill: "none", "data-motif-part": "ballot-box" },
      { d: "M27 28L23 14L50 6L56 27M29 17L34 20L40 12", fill: "none", "data-motif-part": "ballot-paper" },
      { d: "M9 15L14 21M67 11L62 18M8 51H3M72 51H77M28 73H52", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "polish-banner": [
      { d: "M18 7V70M12 70H24", fill: "none", "data-motif-part": "flagpole" },
      { d: "M18 13C34 5 49 23 66 14V46C49 55 34 37 18 45Z", fill: "none", "data-motif-part": "flag" },
      { d: "M18 29C34 21 49 39 66 30", fill: "none", "data-motif-part": "horizontal-bands" },
      { d: "M8 16L4 11M72 19L77 15M34 59L29 65M53 58L58 65M41 68V75", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "liechtenstein-lights": [
      { d: "M7 62L22 43L31 52L44 34L73 63M7 68H73", fill: "none", "data-motif-part": "mountain-ridge" },
      { d: "M24 15L31 23L40 11L49 23L56 15L52 34H28ZM29 29H51", fill: "none", "data-motif-part": "illuminated-crown" },
      { d: "M18 51Q12 46 18 39Q18 44 22 45Q25 50 18 51ZM58 57Q52 52 58 45Q58 50 62 51Q65 56 58 57Z", fill: "none", "data-motif-part": "mountain-fires" },
      { d: "M12 18L16 22M64 18L68 14M40 3V6M33 72L30 76M48 72L51 76", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "czech-proclamation": [
      { d: "M10 22H40V64H10ZM15 17H45V53", fill: "none", "data-motif-part": "proclamation" },
      { d: "M16 30H34M16 37H34M16 44H29M16 51H32", fill: "none", "data-motif-part": "document-lines" },
      { d: "M48 9V66M43 66H53M48 12H74V34H48", fill: "none", "data-motif-part": "flag" },
      { d: "M48 12L61 23L48 34M61 23H74", fill: "none", "data-motif-part": "flag-wedge" },
      { d: "M7 10L12 15M64 44L69 49M61 58L65 64M29 70V76", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "spanish-ribbon": [
      { d: "M11 17H69V49H11ZM11 17L7 12M69 17L73 12", fill: "none", "data-motif-part": "banner" },
      { d: "M11 25H69M11 41H69", fill: "none", "data-motif-part": "horizontal-bands" },
      { d: "M39 58C30 48 21 53 26 59Q30 64 39 61C48 50 57 53 54 59Q50 64 41 61M39 61L32 73M41 61L48 73", fill: "none", "data-motif-part": "ribbon" },
      { d: "M29 6L33 11M51 6L47 11M5 57L10 62M70 57L75 62", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "unity-gate": [
      { d: "M8 65H72M12 60H68V65H12ZM14 30H66V35H14ZM12 26H68V30H12Z", fill: "none", "data-motif-part": "gate-entablature" },
      { d: "M18 35V60M23 35V60M31 35V60M36 35V60M44 35V60M49 35V60M57 35V60M62 35V60", fill: "none", "data-motif-part": "gate-columns" },
      { d: "M30 26V22H50V26M35 22L37 16L41 16L43 22M29 20L26 15L30 12L34 15L34 20M46 20L46 15L50 12L54 15L51 20M40 16V9M36 12L40 9L44 12", fill: "none", "data-motif-part": "quadriga" }
    ],
    "neutrality-parliament": [
      { d: "M10 66H70M15 61H65V66H15ZM16 31L40 16L64 31ZM17 35H63M20 36V61M26 36V61M34 36V61M40 36V61M48 36V61M54 36V61", fill: "none", "data-motif-part": "parliament" },
      { d: "M40 8V16M40 8Q52 3 62 8V16Q52 11 40 16", fill: "none", "data-motif-part": "flag" },
      { d: "M42 11Q52 7 60 11", fill: "none", "data-motif-part": "flag-stripe" },
      { d: "M7 47L11 51M69 51L73 47M9 21L13 25M67 25L71 21", fill: "none", "data-motif-part": "festive-rays" }
    ],
    "belgian-banner": [
      { d: "M19 10V70M14 70H24M19 15Q42 7 64 15V43Q42 35 19 43", fill: "none", "data-motif-part": "banner" },
      { d: "M34 12V40M49 12V40", fill: "none", "data-motif-part": "vertical-bands" },
      { d: "M32 49Q43 55 54 49L49 60L43 57L37 60Z", fill: "none", "data-motif-part": "festive-ribbon" },
      { d: "M8 23L11 27M70 21L74 17M66 56L72 61M29 66L32 71", fill: "none", "data-motif-part": "confetti" }
    ],
    "luxembourg-concert": [
      { d: "M21 57V24L51 17V49M21 31L51 24", fill: "none", "data-motif-part": "music-stems" },
      { d: "M21 57C21 49 8 50 8 58C8 66 21 65 21 57ZM51 49C51 41 38 42 38 50C38 58 51 57 51 49Z", "data-motif-part": "music-notes" },
      { d: "M63 9V17M63 31V39M48 24H55M71 24H78M52 13L57 18M69 30L74 35M74 13L69 18M57 30L52 35", fill: "none", "data-motif-part": "firework" },
      { d: "M31 66L35 71M63 57L68 61M7 17L10 22", fill: "none", "data-motif-part": "confetti" }
    ],
    "three-kings": [
      { d: "M5 37L9 50H25L29 37L20 42L17 33L13 42Z M9 55H25", fill: "none", "data-motif-part": "first-crown" },
      { d: "M28 31L32 46H48L52 31L44 37L40 25L36 37Z M32 51H48", fill: "none", "data-motif-part": "middle-crown" },
      { d: "M51 37L55 50H71L75 37L67 42L63 33L60 42Z M55 55H71", fill: "none", "data-motif-part": "third-crown" },
      { d: "M40 5L42 12L49 14L42 16L40 23L38 16L31 14L38 12Z", "data-motif-part": "star" },
      { d: "M13 63H29V74H13ZM13 67H29M21 63V74M51 63H67V74H51ZM51 67H67M59 63V74", fill: "none", "data-motif-part": "gifts" }
    ],
    "befana-stocking": [
      { d: "M12 17H37V25H12ZM15 25V49L10 54Q4 61 13 66Q18 69 29 65L37 59Q41 55 37 49L34 25M15 34H35", fill: "none", "data-motif-part": "stocking" },
      { d: "M60 8L45 50M43 50L49 52L48 56L41 54Z", fill: "none", "data-motif-part": "broom-handle" },
      { d: "M41 54L48 56L48 62L46 74L27 68L34 59Z M39 57L33 69M43 58L40 71", fill: "none", "data-motif-part": "broom-bristles" },
      { d: "M19 12V7H24V12M29 13L33 7L36 13M64 28L67 34L73 35L68 39L69 45L64 42L59 45L60 39L55 35L61 34Z", fill: "none", "data-motif-part": "sweets-and-star" }
    ],
    "valentine-hearts": [
      { d: "M29 58C22 52 7 42 7 28C7 16 22 13 29 24C37 12 51 18 51 29C51 41 39 51 29 58Z", fill: "none", "data-motif-part": "first-heart" },
      { d: "M57 68C51 63 40 55 40 46C40 37 51 34 57 42C63 34 74 38 74 46C74 55 63 63 57 68Z", fill: "none", "data-motif-part": "second-heart" }
    ],
    "childrens-candies": [
      { d: "M31 16Q39 12 49 16Q55 22 49 28Q39 32 31 28Q25 22 31 16ZM30 19L21 15L22 22L20 29L30 25M50 19L59 15L58 22L60 29L50 25M37 16L34 28M44 16L41 29", transform: "rotate(-14 40 22)", fill: "none", "data-motif-part": "first-wrapped-candy" },
      { d: "M16 45Q24 42 31 45Q36 50 31 56Q24 59 16 56Q12 50 16 45ZM16 47L7 44L8 50L7 56L16 54M32 47L40 44L39 50L40 56L32 54M20 46L17 55M26 45L23 57", transform: "rotate(23 24 51)", fill: "none", "data-motif-part": "second-wrapped-candy" },
      { d: "M50 52Q57 49 64 52Q69 57 64 63Q56 66 50 63Q46 57 50 52ZM50 54L41 50L43 57L41 65L50 61M65 54L74 50L72 57L74 65L65 61M55 52L52 63M61 52L58 64", transform: "rotate(-19 57 58)", fill: "none", "data-motif-part": "third-wrapped-candy" }
    ],
    "mother-rose": [
      { d: "M36 38Q25 37 19 27Q16 20 23 16Q23 9 31 9Q37 3 43 11Q53 11 53 20Q51 31 36 38Z", fill: "none", "data-motif-part": "rose-bloom" },
      { d: "M23 16Q26 26 36 26Q46 26 53 20M31 9Q28 17 36 20Q43 21 43 16Q41 13 37 14", fill: "none", "data-motif-part": "petals" },
      { d: "M36 38Q39 57 39 72M38 54Q26 41 16 45Q20 57 38 59M39 62Q50 49 60 51Q56 62 39 65", fill: "none", "data-motif-part": "stem-and-leaves" },
      { d: "M62 40C57 35 52 32 52 27Q52 21 57 21Q61 21 62 25Q66 18 72 22Q76 25 73 30Q70 35 62 40Z", fill: "none", "data-motif-part": "heart" }
    ],
    "father-handcart": [
      { d: "M9 30H55L50 52H16ZM16 52L13 57H52L50 52", fill: "none", "data-motif-part": "cart-body" },
      { d: "M12 37H53M14 44H52M24 30L27 51M39 30L39 51", fill: "none", "data-motif-part": "side-slats" },
      { d: "M29 62A7 7 0 1 1 15 62A7 7 0 1 1 29 62ZM51 62A7 7 0 1 1 37 62A7 7 0 1 1 51 62ZM22 62H22.1M44 62H44.1", fill: "none", "data-motif-part": "wheels" },
      { d: "M53 51L69 28M65 24L73 30Q77 33 79 29Q80 27 77 25L69 19Q66 17 64 20Q62 22 65 24Z", fill: "none", "data-motif-part": "drawbar" }
    ],
    "carnival-mask": [
      { d: "M19 28Q40 22 61 28L58 49Q55 65 40 74Q25 65 22 49Z", fill: "none", "data-motif-part": "mask-outline" },
      { d: "M18 28L11 13L30 20L40 10L50 20L69 13L62 28Q40 22 18 28Z", fill: "none", "data-motif-part": "harlequin-cap" },
      { d: "M13 10A2 2 0 1 1 9 10A2 2 0 1 1 13 10ZM42 6A2 2 0 1 1 38 6A2 2 0 1 1 42 6ZM71 10A2 2 0 1 1 67 10A2 2 0 1 1 71 10Z", "data-motif-part": "bells" },
      { d: "M25 36Q30 31 35 37Q30 43 25 36ZM45 37Q50 31 55 36Q50 43 45 37Z", "data-motif-part": "eyeholes" },
      { d: "M40 40L37 49H43", fill: "none", "data-motif-part": "nose" },
      { d: "M29 53Q40 60 51 53Q48 65 40 65Q32 65 29 53Z", "data-motif-part": "mouth" }
    ],
    "carnival-streamers": [
      { d: "M16 12C31 12 30 28 17 28S4 44 20 44S34 62 18 69M41 8C57 15 25 26 41 36S55 53 40 61Q33 65 38 73M65 14C50 22 77 30 64 41S54 57 68 68", fill: "none", "stroke-width": 3, "data-motif-part": "streamers" },
      { d: "M7 6L11 9L8 13L4 10ZM32 15L35 11L39 14L36 18ZM71 31L76 32L75 37L70 36ZM6 56L11 54L13 59L8 61ZM55 61L59 64L56 68L52 65Z", "data-motif-part": "confetti" }
    ],
    "halloween-pumpkin": [
      { d: "M40 24C28 15 13 21 9 35C3 53 16 69 31 68Q40 74 49 68C65 69 77 55 72 38C69 24 54 17 40 24ZM26 25C19 34 18 49 22 59M54 25C62 34 62 49 58 59", fill: "none", "data-motif-part": "pumpkin-outline" },
      { d: "M37 22L38 13Q42 7 50 9L48 14Q43 15 43 22", fill: "none", "data-motif-part": "stem" },
      { d: "M24 42L31 33L37 43ZM44 43L50 33L57 42Z", fill: "none", "data-motif-part": "carved-eyes" },
      { d: "M24 51L32 54L32 51L41 54L49 51L49 55L57 51Q53 61 41 62Q30 62 24 51Z", fill: "none", "data-motif-part": "carved-mouth" }
    ],
    "walpurgis-broom": [
      { d: "M39 43L65 9Q67 7 69 9Q71 10 69 13L44 46", fill: "none", "data-motif-part": "broom-handle" },
      { d: "M38 42L45 47L42 52L35 47Z", fill: "none", "data-motif-part": "bound-twigs" },
      { d: "M35 47Q20 51 9 66L30 75Q41 64 42 52M36 51Q26 56 19 70M39 53Q34 63 26 73", fill: "none", "data-motif-part": "twigs" },
      { d: "M20 35V29M17 32H23M53 61V53M49 57H57M26 18L27 15", fill: "none", "data-motif-part": "sparks" }
    ],
    "kings-crown": [
      { d: "M16 24L23 52L57 52L64 24L49 36L40 17L31 36Z", fill: "none" },
      { d: "M23 52L24 61Q40 66 56 61L57 52M28 57Q40 60 52 57", fill: "none" },
      { d: "M40 8L40 14M37 11L43 11M13 16L17 12M63 12L67 16", fill: "none" },
      { d: "M40 43L44 47L40 51L36 47Z" },
      { d: "M9 38L13 43M67 43L71 38M19 68L14 72M61 68L66 72", fill: "none" }
    ]
  });
  function element(name, attrs = {}) {
    const result = document.createElementNS(ns, name);
    for (const [key, value] of Object.entries(attrs)) result.setAttribute(key, String(value));
    return result;
  }
  function dateParts(iso) {
    if (typeof iso !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(iso)) return null;
    const [year, month, day] = iso.split("-").map(Number);
    if (year < 1583 || year > 9999) return null;
    const date = new Date(Date.UTC(year, month - 1, day));
    return date.getUTCFullYear() === year && date.getUTCMonth() === month - 1 && date.getUTCDate() === day ? { year, month, day, date } : null;
  }
  function easter(year) {
    const a = year % 19, b = Math.floor(year / 100), c = year % 100, d = Math.floor(b / 4), e = b % 4;
    const f = Math.floor((b + 8) / 25), g = Math.floor((b - f + 1) / 3), h = (19 * a + b - d - g + 15) % 30;
    const i = Math.floor(c / 4), k = c % 4, l = (32 + 2 * e + 2 * i - h - k) % 7, m = Math.floor((a + 11 * h + 22 * l) / 451);
    const n = h + l - 7 * m + 114;
    return new Date(Date.UTC(year, Math.floor(n / 31) - 1, n % 31 + 1));
  }
  // Decorative northern winter convention, not a forecast. Countries with mixed
  // climates and no regional selection are deliberately left without crystals.
  const winterCrystalCountries = new Set(["DE", "AT", "CH", "LI", "LU", "BE", "NL", "PL", "CZ"]);
  function season(iso, country = "") {
    const value = dateParts(iso); if (!value) return "none";
    if (value.month === 12 && value.day >= 30 || value.month === 1 && value.day === 1) return "stars";
    return winterCrystalCountries.has(country) && value.month === 12 && value.day >= 6 ? "crystals" : "none";
  }
  // Shared cultural identities have their own reviewed country/date scope.
  // They do not inspect calendar names, provider types or employment holidays.
  // BEGIN GENERATED FESTIVAL IDENTITIES
  // Source: contracts/holiday-festival-identities.json; SHA-256 bfbc8820dd8425eb7dc27e0e01aad337a3cbb42d85f21a69e6b1882e2f3fa7e5
  const sharedFestivalMotifs = Object.freeze({"christmas":"christmas-tree","christmas-eve":"santa"});
  const sharedFestivalRules = Object.freeze([
    Object.freeze({"countries":["AD"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["AL"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["AT"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["AT"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["AU"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["AU"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BE"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BE"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BG"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BG"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BG"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BY"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["BY"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CA"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CA"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CH"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CH"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CZ"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CZ"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["CZ"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DE"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DE"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DE"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DK"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DK"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["DK"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["EE"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["EE"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["EG"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["ES"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["ES"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["FR"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["FR"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["GB"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["GB"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["HR"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["HU"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["HU"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["IE"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["IN"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["IN"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["IQ"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2026,"regions":["IQ-KRG","IQ-KRG-CHRISTIAN","IQ-KRG-ASSYRIAN","IQ-KRG-YAZIDI"]}),
    Object.freeze({"countries":["IQ"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2026,"regions":["IQ-KRG-CHRISTIAN"]}),
    Object.freeze({"countries":["IT"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["IT"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["JO"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["JP"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["JP"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LB"],"festivalId":"christmas","month":1,"day":6,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LB"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LI"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LI"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LT"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LT"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LT"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LU"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LU"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LV"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LV"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["LV"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["MC"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["MD"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["MD"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["MT"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["MX"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NL"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NL"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NO"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NO"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NO"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NZ"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["NZ"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["PL"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["PL"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["PL"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["PS"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2026,"regions":["PS-GOV"]}),
    Object.freeze({"countries":["PS"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2026,"regions":["PS-GOV"]}),
    Object.freeze({"countries":["PT"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["RO"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["RO"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["RS"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["RU"],"festivalId":"christmas-eve","month":1,"day":6,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["RU"],"festivalId":"christmas","month":1,"day":7,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SE"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SE"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SI"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SK"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SK"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SK"],"festivalId":"christmas","month":12,"day":26,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SM"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["SY"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":["SY-GOV"]}),
    Object.freeze({"countries":["UA"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["UA"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["US"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["US"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["VA"],"festivalId":"christmas-eve","month":12,"day":24,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["VA"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
    Object.freeze({"countries":["ZA"],"festivalId":"christmas","month":12,"day":25,"fromYear":2026,"toYear":2028,"regions":[]}),
  ]);
  // Independent source: contracts/holiday-cultural-calendar.json; SHA-256 6ab3aea1d90eb9c1c6441bce3fc12987fc66e3aa780aa0c9b1a091db40e93ab6
  const culturalEasterRules = Object.freeze([{"countries":["DE"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["AT"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["CH"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["LI"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["LU"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["BE"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["NL"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["FR"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["IT"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["PL"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["CZ"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["ES"],"regions":["ES-CT","ES-VC","ES-IB","ES-MC"],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[1]},{"countries":["ES"],"regions":["ES-MC"],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["DK"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["NO"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["SE"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"western","dates":{"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"},"dayOffsets":[0,1]},{"countries":["RO"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"orthodox","dates":{"2026":"2026-04-12","2027":"2027-05-02","2028":"2028-04-16"},"dayOffsets":[0]},{"countries":["UA"],"regions":[],"festivalId":"easter","fromYear":2026,"toYear":2028,"calendar":"orthodox","dates":{"2026":"2026-04-12","2027":"2027-05-02","2028":"2028-04-16"},"dayOffsets":[0]}]);
  const culturalAdventRules = Object.freeze([{"countries":["DK"],"regions":[],"festivalId":"advent","fromYear":2026,"toYear":2028},{"countries":["NO"],"regions":[],"festivalId":"advent","fromYear":2026,"toYear":2028},{"countries":["SE"],"regions":[],"festivalId":"advent","fromYear":2026,"toYear":2028},{"countries":["LU"],"regions":[],"festivalId":"advent","fromYear":2026,"toYear":2028}]);
  const culturalRegionParents = Object.freeze({"ES":{"ES-AN":[],"ES-AN-GR":["ES-AN"],"ES-AN-MA":["ES-AN"],"ES-AN-CA":["ES-AN"],"ES-AN-SE":["ES-AN"],"ES-AN-AL":["ES-AN"],"ES-AN-JA":["ES-AN"],"ES-AN-CO":["ES-AN"],"ES-AN-HL":["ES-AN"],"ES-AR":[],"ES-AR-TE":["ES-AR"],"ES-AR-ZG":["ES-AR"],"ES-AR-HU":["ES-AR"],"ES-AS":[],"ES-AS-AS":["ES-AS"],"ES-CB":[],"ES-CB-CB":["ES-CB"],"ES-CE":[],"ES-CL":[],"ES-CL-LE":["ES-CL"],"ES-CL-SG":["ES-CL"],"ES-CL-PL":["ES-CL"],"ES-CL-VA":["ES-CL"],"ES-CL-SO":["ES-CL"],"ES-CL-ZA":["ES-CL"],"ES-CL-SA":["ES-CL"],"ES-CL-AV":["ES-CL"],"ES-CL-BU":["ES-CL"],"ES-CM":[],"ES-CM-TO":["ES-CM"],"ES-CM-CR":["ES-CM"],"ES-CM-CU":["ES-CM"],"ES-CM-GU":["ES-CM"],"ES-CM-AB":["ES-CM"],"ES-CN":[],"ES-CN-LP":["ES-CN"],"ES-CN-LP-FV":["ES-CN-LP","ES-CN"],"ES-CN-LP-GC":["ES-CN-LP","ES-CN"],"ES-CN-LP-LA":["ES-CN-LP","ES-CN"],"ES-CN-SC":["ES-CN"],"ES-CN-SC-EH":["ES-CN-SC","ES-CN"],"ES-CN-SC-LG":["ES-CN-SC","ES-CN"],"ES-CN-SC-LP":["ES-CN-SC","ES-CN"],"ES-CN-SC-TE":["ES-CN-SC","ES-CN"],"ES-CT":[],"ES-CT-TG":["ES-CT"],"ES-CT-GI":["ES-CT"],"ES-CT-BA":["ES-CT"],"ES-CT-LD":["ES-CT"],"ES-EX":[],"ES-EX-CC":["ES-EX"],"ES-EX-BA":["ES-EX"],"ES-GA":[],"ES-GA-OR":["ES-GA"],"ES-GA-LG":["ES-GA"],"ES-GA-PV":["ES-GA"],"ES-GA-AC":["ES-GA"],"ES-IB":[],"ES-IB-PM":["ES-IB"],"ES-MC":[],"ES-MC-MU":["ES-MC"],"ES-MD":[],"ES-MD-MD":["ES-MD"],"ES-ML":[],"ES-NC":[],"ES-NC-NA":["ES-NC"],"ES-PV":[],"ES-PV-AA":["ES-PV"],"ES-PV-GP":["ES-PV"],"ES-PV-VZ":["ES-PV"],"ES-RI":[],"ES-RI-LR":["ES-RI"],"ES-VC":[],"ES-VC-VN":["ES-VC"],"ES-VC-CS":["ES-VC"],"ES-VC-AN":["ES-VC"]}});
  // END GENERATED FESTIVAL IDENTITIES
  function cultureApplies(rule, value, country, region) {
    if (!rule.countries.includes(country) || value.year < rule.fromYear || value.year > rule.toYear) return false;
    if (!rule.regions.length) return true;
    const parents = culturalRegionParents[country]?.[region] || [];
    return rule.regions.some(scope => scope === region || parents.includes(scope));
  }
  function easterFestival(iso, value, country, region) {
    const rule = culturalEasterRules.find(item => {
      if (!cultureApplies(item, value, country, region)) return false;
      const feast = dateParts(item.dates[String(value.year)]);
      return feast && item.dayOffsets.includes((value.date - feast.date) / 86400000);
    });
    return rule?.festivalId || "";
  }
  function festival(iso, country = "", region = "") {
    const value = dateParts(iso); if (!value) return "";
    const rule = sharedFestivalRules.find(item => item.countries.includes(country) &&
      value.year >= item.fromYear && value.year <= item.toYear &&
      value.month === item.month && value.day === item.day &&
      (!item.regions.length || item.regions.includes(region)));
    return rule?.festivalId || easterFestival(iso, value, country, region);
  }
  // Existing national and other cultural motifs retain their own scope.
  const holidayCountries = new Set(["DE", "AT", "CH", "LI", "LU", "BE", "NL", "FR", "IT", "PL", "CZ", "ES"]);
  const nationalMotifs = Object.freeze({
    "it-republic-day": "italian-ballot",
    "pl-independence-day": "polish-banner",
    "li-national-day": "liechtenstein-lights",
    "cz-independence-day": "czech-proclamation",
    "es-national-day": "spanish-ribbon",
    "de-unity-day": "unity-gate",
    "at-national-day": "neutrality-parliament",
    "ch-national-day": "swiss-lantern",
    "fr-national-day": "french-rosette",
    "be-national-day": "belgian-banner",
    "lu-national-day": "luxembourg-concert",
    "nl-kings-day": "kings-crown"
  });
  function nationalFestival(value, country) {
    const { year, month, day } = value;
    // Italy celebrated on June 2 in 1947 and 1948 before the permanent law.
    // Law 200/1986 puts the 40th anniversary on June 2 rather than June 1.
    if (country === "IT" && year >= 1947 && month === 6) {
      const firstSunday = year >= 1977 && year <= 2000 && year !== 1986;
      if (firstSunday ? day <= 7 && value.date.getUTCDay() === 0 : day === 2) return "it-republic-day";
    }
    if (country === "PL" && (year === 1937 || year === 1938 || year >= 1989) && month === 11 && day === 11) return "pl-independence-day";
    // National celebration since 1940, retained by law in 1990.
    if (country === "LI" && year >= 1940 && month === 8 && day === 15) return "li-national-day";
    // Modern Czech Republic retains the anniversary of the 1918 proclamation.
    if (country === "CZ" && year >= 1993 && month === 10 && day === 28) return "cz-independence-day";
    // Verified national rule: RD 3217/1981 effective 1982, Law 18/1987.
    if (country === "ES" && year >= 1982 && month === 10 && day === 12) return "es-national-day";
    if (country === "DE" && year >= 1990 && month === 10 && day === 3) return "de-unity-day";
    if (country === "AT" && year >= 1965 && month === 10 && day === 26) return "at-national-day";
    if (country === "CH" && year >= 1994 && month === 8 && day === 1) return "ch-national-day";
    if (country === "FR" && year >= 1880 && month === 7 && day === 14) return "fr-national-day";
    if (country === "BE" && year >= 1890 && month === 7 && day === 21) return "be-national-day";
    // Official sources differ on the first summer celebration; 1964 onward is unambiguous.
    if (country === "LU" && year >= 1964 && month === 6 && day === 23) return "lu-national-day";
    if (country === "NL" && year >= 2014 && month === 4) {
      const observed = new Date(Date.UTC(year, 3, 27)).getUTCDay() === 0 ? 26 : 27;
      if (day === observed) return "nl-kings-day";
    }
    return "";
  }
  // Cultural motifs in documented regions and years, independent of days off.
  const culturalMotifs = Object.freeze({
    "es-three-kings": "three-kings",
    "it-befana": "befana-stocking",
    "nl-pakjesavond": "pakjesavond-shoe",
    "fr-may-muguet": "may-lily-of-the-valley",
    "pl-all-saints": "polish-memorial-lights",
    "de-sn-hexenbrennen": "walpurgis-broom",
    "de-halloween": "halloween-pumpkin",
    "de-mothers-day": "mother-rose",
    "de-totensonntag": "memorial-gravestone",
    "de-international-childrens-day": "childrens-candies",
    "de-world-childrens-day": "childrens-candies"
  });
  function culturalFestival({ year, month, day, date }, country, region) {
    if (month === 1 && day === 6) {
      if (country === "ES" && year >= 1984) return "es-three-kings";
      if (country === "IT" && year >= 1986) return "it-befana";
    }
    // France: documented modern May 1 muguet tradition; 2002 is a conservative display boundary.
    if (country === "FR" && year >= 2002 && month === 5 && day === 1) return "fr-may-muguet";
    // Poland: 1 November is explicitly listed in the 1951 days-off act; no earlier historical assertion.
    if (country === "PL" && year >= 1951 && month === 11 && day === 1) return "pl-all-saints";
    // Modern display range only; Pakjesavond is the Dutch gift evening, not a statutory holiday.
    if (country === "NL" && year >= 2000 && month === 12 && day === 5)
      return "nl-pakjesavond";
    if (country === "DE" && region === "DE-SN" && month === 4 && day === 30 && year >= 1991)
      return "de-sn-hexenbrennen";
    if (country === "DE" && month === 10 && day === 31 && year >= 2000)
      return "de-halloween";
    if (country === "DE" && year >= 1991 && month === 5 && day >= 8 && day <= 14 && date.getUTCDay() === 0)
      return "de-mothers-day";
    if (country === "DE" && year >= 1991) {
      // Sunday before Advent: 20–26 November, not always the last Sunday in November.
      if (month === 11 && day >= 20 && day <= 26 && date.getUTCDay() === 0) return "de-totensonntag";
      if (month === 6 && day === 1) return "de-international-childrens-day";
      if (month === 9 && day === 20) return "de-world-childrens-day";
    }
    return "";
  }
  function holiday(iso, country = "", region = "") {
    const value = dateParts(iso); if (!value) return "none";
    const identity = festival(iso, country, region);
    const shared = sharedFestivalMotifs[identity];
    if (shared) return shared;
    if (identity === "easter") return "eggs";
    const key = value.month + "-" + value.day;
    const fixed = { "12-6": "boots", "12-24": "santa", "12-31": "rocket", "1-1": "glass" }[key];
    if (!country) return fixed || "none";
    if (!holidayCountries.has(country)) return "none";
    const national = nationalMotifs[nationalFestival(value, country)];
    if (national) return national;
    const cultural = culturalMotifs[culturalFestival(value, country, region)];
    if (cultural) return cultural;
    // With an explicit country Christmas follows only the reviewed local feast.
    // The general Christmas Eve decoration above remains for no country choice.
    if (fixed && fixed !== "santa") return fixed;
    const daysFromEaster = (value.date.getTime() - easter(value.year).getTime()) / 86400000;
    if (country === "DE" && value.year >= 1991) {
      const valentine = value.month === 2 && value.day === 14;
      if (daysFromEaster === -47) return valentine ? "valentine-carnival" : "carnival-mask";
      if (daysFromEaster === -48 || daysFromEaster === -46)
        return valentine ? "valentine-carnival-streamers" : "carnival-streamers";
      if (valentine) return "valentine-hearts";
      if (daysFromEaster === 39) return "father-handcart";
    }
    return "none";
  }
  function connection(notes, kde) {
    return notes === true ? kde === true ? "both" : "notes" : kde === true ? "kde" : "none";
  }
  function tray({ connected = "none", sync = false, mode = "flower" } = {}) {
    if (!Object.hasOwn(colors, connected) || !["flower", "camera", "phone"].includes(mode) || typeof sync !== "boolean") throw new TypeError("invalid_appearance_preview");
    const svg = element("svg", { viewBox: "0 0 256 256", width: 128, height: 128, "aria-hidden": "true", focusable: "false" });
    const color = colors[connected];
    if (mode === "phone") {
      svg.append(element("rect", { x: 57, y: 10, width: 142, height: 236, rx: 23, fill: "#55291c", stroke: "#d8b25c", "stroke-width": 6 }),
        element("rect", { x: 68, y: 34, width: 120, height: 183, rx: 6, fill: "#e9ddbd" }),
        element("path", { d: "M108 23H148M119 232H137", fill: "none", stroke: "#d8b25c", "stroke-width": 5, "stroke-linecap": "round" }));
    } else {
      svg.append(element("rect", { x: 40, y: 28, width: 196, height: 202, rx: 12, fill: "#e9ddbd", stroke: "#b8a87f", "stroke-width": 2 }),
        element("rect", { x: 20, y: 16, width: 200, height: 222, rx: 16, fill: "#55291c", stroke: "#2b140c", "stroke-width": 3 }),
        element("rect", { x: 42, y: 36, width: 158, height: 182, rx: 9, fill: "none", stroke: "#d8b25c", "stroke-width": 4 }));
    }
    if (mode === "camera") {
      const group = element("g", { "data-appearance-shape": "camera", stroke: color, "stroke-width": 6, fill: "none", "stroke-linejoin": "round" });
      group.append(element("path", { d: "M72 104H98L108 87H140L150 104H174V163H72Z" }), element("circle", { cx: 123, cy: 132, r: 19 })); svg.append(group);
    } else {
      const group = element("g", { "data-appearance-shape": "flower", transform: "translate(121,127.5) scale(1.9) translate(-32,-32)", fill: "none", stroke: color,
        "stroke-width": 2.6, "stroke-linejoin": "round", "stroke-linecap": "round" });
      for (const d of petals) group.append(element("path", { d })); svg.append(group);
    }
    if (sync) svg.append(element("path", { "data-appearance-shape": "sync", d: "M59 114A67 67 0 0 1 176 82M176 65V95L149 85M183 143A67 67 0 0 1 66 175M66 193V163L93 173",
      fill: "none", stroke: "#f7d777", "stroke-width": 9, "stroke-linecap": "round", "stroke-linejoin": "round" }));
    svg.dataset.connection = connected; svg.dataset.mode = mode; return svg;
  }
  function stamp(kind) {
    const carnival = kind === "valentine-carnival" ? "carnival-mask" :
      kind === "valentine-carnival-streamers" ? "carnival-streamers" : "";
    if (!carnival && !Object.hasOwn(shapes, kind)) return null;
    const parts = carnival ? [
      ...shapes["valentine-hearts"].map(shape => ({ ...shape, transform: "translate(1 1) scale(.56)" })),
      ...shapes[carnival].map(shape => ({ ...shape, transform: "translate(31 32) scale(.60)" }))
    ] : shapes[kind];
    const svg = element("svg", { viewBox: "0 0 80 80", "aria-hidden": "true", focusable: "false" });
    svg.dataset.appearanceWatermark = kind;
    for (const shape of parts) svg.append(element("path", { fill: "currentColor", stroke: "currentColor", "stroke-width": 2,
      "stroke-linecap": "round", "stroke-linejoin": "round", ...(kind === "rocket" ? { transform: "rotate(20 40 40)" } : {}),
      ...(typeof shape === "string" ? { d: shape } : shape) }));
    return svg;
  }
  function adventSunday(iso, country, region) {
    const value = dateParts(iso);
    if (!value || value.month < 11 || value.date.getUTCDay() !== 0) return 0;
    const legacy = (country === "DE" || country === "AT") && value.year >= 1950;
    if (!legacy && !culturalAdventRules.some(rule => cultureApplies(rule, value, country, region))) return 0;
    // The fourth Sunday is the last Sunday strictly before December 25.
    const fourth = new Date(Date.UTC(value.year, 11, 24));
    fourth.setUTCDate(24 - fourth.getUTCDay());
    const count = 4 - (fourth - value.date) / (7 * 86400000);
    return count >= 1 && count <= 4 ? count : 0;
  }

  function adventStamp(iso, country, region) {
    const count = adventSunday(iso, country, region);
    if (!count) return null;
    const svg = element("svg", { viewBox: "0 0 80 80", "aria-hidden": "true", focusable: "false",
      "data-appearance-watermark": "advent" });
    const outline = { fill: "none", stroke: "currentColor", "stroke-width": 2,
      "stroke-linecap": "round", "stroke-linejoin": "round" };
    svg.append(element("path", { ...outline, "data-motif-part": "advent-wreath",
      d: "M8 63Q40 73 72 63M12 64L9 57M19 67L17 60M26 68L23 62M54 68L57 62M61 67L63 60M68 64L71 57M16 67L12 72M24 69L21 75M56 69L59 75M64 67L68 72" }));
    for (let index = 0; index < count; index++) {
      const transform = `translate(${40 + 17 * (index - (count - 1) / 2)} 0)`;
      svg.append(element("path", { ...outline, transform, "data-motif-part": "advent-candle",
        d: "M-4 62V44Q0 42 4 44V62M0 43V40" }),
        element("path", { ...outline, fill: "currentColor", transform, "data-motif-part": "advent-flame",
          d: "M0 27C2 32 5 34 3 37Q0 41 -3 37C-5 34 -2 30 0 27Z" }));
    }
    return svg;
  }
  function dailyStamp(iso, choice) {
    if (choice !== "auto") return stamp(choice);
    const existing = stamp(holiday(iso, context.country, context.region));
    const identity = festival(iso, context.country, context.region);
    if (existing && identity) existing.dataset.festivalId = identity;
    const advent = adventStamp(iso, context.country, context.region);
    if (!existing || !advent) return existing || advent;

    // Keep each original 80-unit drawing in its own space with a visible gutter.
    const pair = element("svg", { viewBox: "0 0 172 80", "aria-hidden": "true", focusable: "false",
      "data-appearance-pair": "" });
    [advent, existing].forEach((image, index) => {
      const motif = element("g", { transform: `translate(${index * 92} 0)`,
        "aria-hidden": "true", "data-appearance-watermark": image.dataset.appearanceWatermark });
      if (image.dataset.festivalId) motif.dataset.festivalId = image.dataset.festivalId;
      motif.append(...image.childNodes);
      pair.append(motif);
    });
    return pair;
  }
  function crystal() {
    const svg = element("svg", { viewBox: "0 0 80 80", "aria-hidden": "true", focusable: "false" });
    for (let angle = 0; angle < 360; angle += 60) svg.append(element("path", { d: "M40 40V6M40 16L30 9M40 16L50 9M40 27L26 17M40 27L54 17",
      transform: "rotate(" + angle + " 40 40)", fill: "none", stroke: "currentColor", "stroke-width": 2.2, "stroke-linecap": "round" }));
    return svg;
  }
  function star() {
    const svg = element("svg", { viewBox: "0 0 80 80", "aria-hidden": "true", focusable: "false" });
    svg.append(element("path", { d: "M40 5L49 29L75 30L55 47L62 73L40 58L18 73L25 47L5 30L31 29Z", fill: "currentColor" })); return svg;
  }
  let context = { today: "", country: "", region: "", developer: false, locked: true, seasonalEffects: true };
  const defaults = () => ({ connected: "auto", mode: "auto", sync: false, season: "auto", holiday: "auto", date: "" });
  let preview = defaults(), panel = null, backgroundKey = "", nativeActive = false, nativeSender = null;
  function stopNative() { if (nativeActive) nativeSender?.(null); nativeActive = false; }
  function nativeResult(result) {
    nativeActive = context.developer && !context.locked && result?.ok === true && result?.active === true;
    const t = text => window.MagnolieI18n?.gettext(text) || text;
    if (panel?.status) panel.status.textContent = result?.ok === false ? "TEST · " +
      t("Saved developer mode is required.") : nativeActive ? "TEST · " + t("OS tray icon (60 s)") : "";
    apply();
  }
  function simulated() { return context.developer && !context.locked && (nativeActive || Object.keys(preview).some(key => preview[key] !== defaults()[key])); }
  function day(node, iso) {
    node.dataset.appearanceDate = iso;
    node.querySelectorAll(":scope > .magnolie-feiertags-schatten").forEach(old => old.remove());
    if (context.locked || !context.seasonalEffects) return;
    const image = dailyStamp(iso, simulated() ? preview.holiday : "auto");
    if (image) { image.classList.add("magnolie-feiertags-schatten"); node.append(image); }
  }
  function apply() {
    const test = simulated(), date = test && preview.date || context.today;
    const backdrop = context.locked || !context.seasonalEffects ? "none"
      : test && preview.season !== "auto" ? preview.season : season(date, context.country);
    const desktop = document.querySelector("#schreibtisch");
    const key = backdrop + ":" + test;
    if (desktop && (key !== backgroundKey || backdrop !== "none" && !desktop.querySelector("#magnolie-saison"))) {
      desktop.querySelector("#magnolie-saison")?.remove(); backgroundKey = key;
      if (backdrop !== "none") {
        const layer = document.createElement("div"); layer.id = "magnolie-saison"; layer.setAttribute("aria-hidden", "true"); layer.dataset.season = backdrop;
        function addMotif(left, top, size, angle, accent) {
          const image = backdrop === "stars" ? star() : crystal();
          image.style.left = left + "%"; image.style.top = top + "%";
          image.style.width = size + "px"; image.style.transform = "rotate(" + angle + "deg)";
          if (accent) image.dataset.seasonAccent = accent;
          layer.append(image);
        }
        for (let index = 0; index < 28; index++) {
          addMotif(index * 37 % 97, index * 53 % 95, [12, 18, 23, 29, 35][index % 5], index * 29 % 60);
        }
        // Fixed accents in the gaps: subtle brightness variation without a redraw flicker.
        for (const motif of [[7, 25, 15, 12, "soft"], [58, 36, 18, 33, "bright"], [86, 37, 13, 54, "soft"],
          [20, 79, 17, 26, "soft"], [64, 53, 21, 8, "bright"], [73, 68, 14, 41, "soft"]]) addMotif(...motif);
        desktop.prepend(layer);
      }
    }
    document.body.toggleAttribute("data-appearance-test", test);
    let badge = document.querySelector("#magnolie-test-hinweis");
    if (test && !badge) {
      badge = document.createElement("span"); badge.id = "magnolie-test-hinweis"; badge.setAttribute("role", "status");
      badge.textContent = "TEST · " + (window.MagnolieI18n?.gettext("Preview") || "Preview"); document.body.append(badge);
    } else if (!test) badge?.remove();
    for (const node of document.querySelectorAll(".wo-tag[data-appearance-date]")) day(node, node.dataset.appearanceDate);
    if (panel && (!panel.attached || panel.root.isConnected)) {
      panel.attached ||= panel.root.isConnected;
      panel.icon.replaceChildren(tray({ connected: preview.connected === "auto" ? "none" : preview.connected,
        mode: preview.mode === "auto" ? "flower" : preview.mode, sync: preview.sync }));
      panel.sample.replaceChildren();
      const image = dailyStamp(date, preview.holiday);
      if (image) panel.sample.append(image);
    } else panel = null;
  }
  function update({ today, country = "", region = "", developer, locked, seasonalEffects }) {
    context = { today: dateParts(today) ? today : "", country, region, developer: developer === true,
      locked: locked !== false, seasonalEffects: seasonalEffects !== false };
    if (!context.developer || context.locked) { stopNative(); nativeSender = null; preview = defaults(); panel = null; }
    apply();
  }
  function mountDeveloper(root, translate, sendNative = null) {
    if (!SHOW_DEVELOPER_PREVIEW || !context.developer || context.locked) return;
    const t = translate;
    const section = document.createElement("section"); section.className = "magnolie-darstellungstest"; section.id = "entwickler-darstellung";
    const heading = document.createElement("h3"); heading.textContent = "TEST · " + t("Preview");
    const hint = document.createElement("p"); hint.className = "einst-hinweis"; hint.textContent = t("Visual test only; no connections or permissions are changed.");
    section.append(heading, hint);
    function changed() { if (section.isConnected && context.developer && !context.locked) apply(); }
    function select(key, title, choices) {
      const label = document.createElement("label"), input = document.createElement("select");
      label.className = "formzeile"; label.append(document.createTextNode(t(title))); input.className = "feld"; input.dataset.appearanceTest = key;
      for (const [value, text, dateLabel] of choices) { const option = document.createElement("option"); option.value = value; option.textContent = t(text) + (dateLabel ? " · " + dateLabel : ""); input.append(option); }
      input.value = preview[key]; input.addEventListener("change", () => {
        if (!section.isConnected || !context.developer || context.locked || !choices.some(([value]) => value === input.value)) return;
        preview[key] = input.value; changed();
      }); label.append(input); section.append(label);
    }
    select("connected", "Tray preview", [["auto", "Automatic"], ["none", "None"], ["notes", "Notes"], ["kde", "KDE Connect"], ["both", "Both connected"]]);
    select("mode", "Phone", [["auto", "Automatic"], ["flower", "Magnolie"], ["camera", "Camera"], ["phone", "Phone"]]);
    const syncRow = document.createElement("label"), sync = document.createElement("input"); sync.type = "checkbox"; sync.checked = preview.sync;
    sync.dataset.appearanceTest = "sync"; syncRow.className = "hak"; syncRow.append(sync, document.createTextNode(" " + t("Synchronization")));
    sync.addEventListener("change", () => { if (section.isConnected && context.developer && !context.locked) { preview.sync = sync.checked; changed(); } }); section.append(syncRow);
    select("season", "Seasonal background", [["auto", "Automatic"], ["none", "None"], ["crystals", "Snowflakes"], ["stars", "Stars"]]);
    select("holiday", "Holiday watermark", [["auto", "Automatic"], ["none", "None"], ["boots", "Boots"], ["santa", "Santa Claus"], ["rocket", "Rocket"], ["glass", "Champagne glass"], ["eggs", "Easter eggs"],
      ["italian-ballot", "Italy"], ["polish-banner", "Poland"], ["liechtenstein-lights", "Liechtenstein"],
      ["czech-proclamation", "Czech Republic"], ["spanish-ribbon", "Spain"],
      ["three-kings", "Spain", "01-06"], ["befana-stocking", "Italy", "01-06"],
      ["pakjesavond-shoe", "Netherlands", "12-05"], ["polish-memorial-lights", "Poland", "11-01"],
      ["may-lily-of-the-valley", "France", "05-01"],
      ["walpurgis-broom", "Saxony", "04-30"],
      ["halloween-pumpkin", "Germany", "10-31"], ["carnival-mask", "Germany", "Faschingsdienstag"],
      ["carnival-streamers", "Germany", "Rosenmontag / Aschermittwoch"],
      ["mother-rose", "Germany", "Muttertag"], ["father-handcart", "Germany", "Vatertag"],
      ["childrens-candies", "Germany", "06-01 / 09-20"],
      ["valentine-hearts", "Germany", "02-14"],
      ["unity-gate", "Germany"], ["neutrality-parliament", "Austria"], ["swiss-lantern", "Switzerland"], ["french-rosette", "France"], ["kings-crown", "Netherlands"], ["belgian-banner", "Belgium"], ["luxembourg-concert", "Luxembourg"]]);
    const dateRow = document.createElement("label"), date = document.createElement("input"); date.type = "date"; date.className = "feld"; date.value = preview.date;
    date.dataset.appearanceTest = "date"; dateRow.className = "formzeile"; dateRow.append(document.createTextNode(t("Date")), date); section.append(dateRow);
    date.addEventListener("change", () => {
      if (!section.isConnected || !context.developer || context.locked || date.value && !dateParts(date.value)) return;
      preview.date = date.value; changed();
    });
    const samples = document.createElement("div"), icon = document.createElement("div"), sample = document.createElement("div");
    samples.className = "magnolie-testmuster"; icon.dataset.appearanceSample = "tray"; sample.dataset.appearanceSample = "watermark";
    samples.append(icon, sample); section.append(samples);
    const reset = document.createElement("button"); reset.type = "button"; reset.className = "knopf klein"; reset.textContent = t("Reset preview");
    reset.addEventListener("click", () => {
      if (!section.isConnected || !context.developer || context.locked) return;
      stopNative(); preview = defaults();
      for (const input of section.querySelectorAll("[data-appearance-test]")) {
        if (input.type === "checkbox") input.checked = false; else input.value = preview[input.dataset.appearanceTest];
      }
      changed();
    }); section.append(reset);
    const status = document.createElement("p"); status.className = "einst-hinweis"; status.dataset.appearanceNativeStatus = "true"; status.setAttribute("role", "status");
    if (typeof sendNative === "function") {
      nativeSender = sendNative;
      const test = document.createElement("button"); test.type = "button"; test.className = "knopf klein"; test.dataset.appearanceNative = "true";
      test.textContent = "TEST · " + t("OS tray icon (60 s)");
      test.addEventListener("click", () => {
        if (!section.isConnected || !context.developer || context.locked) return;
        nativeActive = true;
        sendNative({ connection: preview.connected === "auto" ? "none" : preview.connected,
          mode: preview.mode === "auto" ? "flower" : preview.mode, sync: preview.sync });
        changed();
      }); section.append(test, status);
    }
    root.append(section); panel = { root: section, icon, sample, status, attached: false }; apply();
  }
  // Only the explicit OS-test button calls a supplied visual-only bridge callback.
  // Ordinary preview selectors never call native APIs or persist anything.
  window.MagnolieAppearance = Object.freeze({ connection, season, festival, holiday, adventSunday, tray, stamp, crystal, star, update, day, mountDeveloper, nativeResult });
})();
