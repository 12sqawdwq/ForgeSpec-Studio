// Example library on the start screen. Images are tiles cut from docs/images/gallery/, i.e. real
// workbench renders of models the geometry service built and checked; clicking a card fills the brief.
export type LibraryCategory = "fasteners" | "bearings" | "gears" | "structural" | "engine-parts";
export type LibraryKind = "standard" | "custom" | "assembly";

export interface LibraryItem {
  id: string;
  category: LibraryCategory;
  kind: LibraryKind;
  title: { zh: string; en: string };
  brief: { zh: string; en: string };
}

const item = (category: LibraryCategory, slug: string, kind: LibraryKind, zh: [string, string], en: [string, string]): LibraryItem => ({
  id: `${category}--${slug}`,
  category,
  kind,
  title: { zh: zh[0], en: en[0] },
  brief: { zh: zh[1], en: en[1] },
});

export const LIBRARY_CATEGORIES: LibraryCategory[] = ["fasteners", "bearings", "gears", "structural", "engine-parts"];

export const LIBRARY: LibraryItem[] = [
  item("structural", "block", "custom", ["沉孔安装块", "生成一个 100x60x20mm 安装块，四角 M6 沉孔"], ["Counterbored block", "Mounting block 100x60x20 mm with four M6 counterbored corner holes"]),
  item("fasteners", "socket-head", "standard", ["内六角圆柱头螺钉", "ISO 4762 M8x30 内六角圆柱头螺钉"], ["Socket head cap screw", "ISO 4762 M8x30 socket head cap screw"]),
  item("gears", "planetary", "assembly", ["NGW 行星齿轮", "NGW 行星齿轮组，模数 2，太阳轮 18 齿，行星轮 27 齿，内齿圈 72 齿，三个行星轮"], ["NGW planetary set", "NGW planetary gear set, module 2, sun z18, planets z27, ring z72, three planets"]),
  item("bearings", "deep-groove", "standard", ["深沟球轴承", "GB/T 276 6205 深沟球轴承"], ["Deep groove ball bearing", "GB/T 276 6205 deep groove ball bearing"]),
  item("engine-parts", "crankshaft", "custom", ["直列四缸曲轴", "直列四缸曲轴，缸距 96mm，行程 86mm，主轴颈 Ø55，连杆轴颈 Ø48"], ["Inline-4 crankshaft", "Inline-4 crankshaft, 96 mm cylinder spacing, 86 mm stroke, Ø55 mains, Ø48 pins"]),
  item("structural", "flange", "custom", ["圆法兰", "圆法兰，外径 120mm，厚 14mm，中心孔 Ø40，6 个 M8 孔分布在 Ø95 圆上"], ["Round flange", "Round flange, 120 mm OD, 14 mm thick, Ø40 bore, six M8 holes on a Ø95 bolt circle"]),
  item("gears", "worm-pair", "assembly", ["蜗轮蜗杆副", "蜗轮蜗杆副，模数 4，单头蜗杆，蜗轮 40 齿"], ["Worm pair", "Worm pair, module 4, single-start worm, 40-tooth wheel"]),
  item("fasteners", "hex-bolt", "standard", ["六角头螺栓", "ISO 4017 M10x40 六角头螺栓"], ["Hex head bolt", "ISO 4017 M10x40 hex head bolt"]),
  item("engine-parts", "blade-disk", "custom", ["压气机整体叶盘", "压气机整体叶盘，轮毂 Ø120，叶尖 Ø300，24 片叶片，轴向宽 40mm"], ["Compressor blisk", "Compressor blisk, Ø120 hub, Ø300 tip, 24 blades, 40 mm axial width"]),
  item("bearings", "angular-contact", "standard", ["角接触球轴承", "GB/T 292 7206C 角接触球轴承"], ["Angular contact bearing", "GB/T 292 7206C angular contact ball bearing"]),
  item("structural", "bracket", "custom", ["L 形支架", "L 形支架，宽 60mm，底边 80mm，高 70mm，厚 8mm，每边两个 M6 孔"], ["L bracket", "L bracket, 60 mm wide, 80 mm base, 70 mm tall, 8 mm thick, two M6 holes per leg"]),
  item("gears", "spur-pair", "assembly", ["直齿轮副", "直齿圆柱齿轮副，模数 2，20 齿配 50 齿"], ["Spur gear pair", "Spur gear pair, module 2, 20 and 50 teeth"]),
  item("engine-parts", "engine-block", "custom", ["直列四缸缸体", "直列四缸缸体，缸径 86mm，缸距 96mm，缸体高 220mm，宽 210mm"], ["Inline-4 engine block", "Inline-4 engine block, 86 mm bore, 96 mm spacing, 220 mm deck height, 210 mm wide"]),
  item("fasteners", "hex-nut", "standard", ["六角螺母", "ISO 4032 M10 六角螺母"], ["Hex nut", "ISO 4032 M10 hex nut"]),
  item("gears", "helical-pair", "assembly", ["斜齿轮副", "斜齿圆柱齿轮副，模数 2，螺旋角 15°，24 齿配 48 齿"], ["Helical gear pair", "Helical gear pair, module 2, 15° helix, 24 and 48 teeth"]),
  item("structural", "plate", "custom", ["安装板", "安装板 160x90x8mm，四角 M5 通孔，边距 12mm"], ["Mounting plate", "Mounting plate 160x90x8 mm with four M5 corner holes, 12 mm from the edges"]),
  item("engine-parts", "piston", "custom", ["活塞", "发动机活塞，直径 86mm，高 70mm，活塞销孔 Ø22"], ["Piston", "Engine piston, Ø86, 70 mm tall, Ø22 pin bore"]),
  item("bearings", "thrust", "standard", ["推力球轴承", "GB/T 301 51208 推力球轴承"], ["Thrust ball bearing", "GB/T 301 51208 thrust ball bearing"]),
  item("gears", "bevel-pair", "assembly", ["锥齿轮副", "直齿锥齿轮副，模数 3，20 齿配 40 齿，轴交角 90°"], ["Bevel gear pair", "Straight bevel gear pair, module 3, 20 and 40 teeth, 90° shaft angle"]),
  item("fasteners", "washer", "standard", ["平垫圈", "ISO 7089 M10 平垫圈"], ["Plain washer", "ISO 7089 M10 plain washer"]),
  item("engine-parts", "cylinder-head", "custom", ["双顶置凸轮缸盖", "直列四缸 DOHC 缸盖，缸径 86mm，缸距 96mm，宽 180mm"], ["DOHC cylinder head", "Inline-4 DOHC cylinder head, 86 mm bore, 96 mm spacing, 180 mm wide"]),
  item("structural", "shaft", "custom", ["光轴", "光轴 Ø30x160mm，两端倒角 1mm"], ["Plain shaft", "Plain shaft Ø30x160 mm with 1 mm chamfers"]),
  item("gears", "rack-pinion", "assembly", ["齿轮齿条", "齿轮齿条副，模数 2，小齿轮 25 齿"], ["Rack and pinion", "Rack and pinion, module 2, 25-tooth pinion"]),
  item("engine-parts", "connecting-rod", "custom", ["连杆", "连杆，中心距 145mm，大头孔 Ø52，小头孔 Ø24，厚 22mm"], ["Connecting rod", "Connecting rod, 145 mm centres, Ø52 big end, Ø24 small end, 22 mm thick"]),
  item("fasteners", "dowel", "standard", ["圆柱销", "ISO 8734 8x32 圆柱销"], ["Dowel pin", "ISO 8734 8x32 dowel pin"]),
  item("structural", "spacer", "custom", ["轴套垫片", "垫套，外径 40mm，内径 30mm，长 20mm"], ["Spacer sleeve", "Spacer sleeve, Ø40 outside, Ø30 inside, 20 mm long"]),
  item("engine-parts", "camshaft", "custom", ["凸轮轴", "凸轮轴 Ø26，长 420mm，8 个凸轮"], ["Camshaft", "Camshaft Ø26, 420 mm long, 8 lobes"]),
  item("fasteners", "key", "standard", ["平键", "DIN 6885 6x6x28 平键"], ["Parallel key", "DIN 6885 6x6x28 parallel key"]),
  item("engine-parts", "flywheel", "custom", ["飞轮", "飞轮，外径 300mm，带起动齿圈"], ["Flywheel", "Flywheel, Ø300, with starter ring gear"]),
  item("fasteners", "circlip", "standard", ["轴用挡圈", "DIN 471 12 轴用弹性挡圈"], ["Shaft circlip", "DIN 471 12 external circlip"]),
  item("engine-parts", "casing", "custom", ["回转机匣", "回转机匣，长 600mm，进口 Ø320，出口 Ø240"], ["Revolved casing", "Revolved casing, 600 mm long, Ø320 inlet, Ø240 outlet"]),
];

export const libraryImage = (it: LibraryItem) => `${import.meta.env.BASE_URL}library/${it.id}.webp`;
