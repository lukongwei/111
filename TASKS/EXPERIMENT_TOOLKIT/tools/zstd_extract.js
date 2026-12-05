// 解压 DSH 会话轨迹：session.v4.jsonl.zstd → .jsonl
//
// 文件格式（实测）：
//   - 逐条追加写，每条记录一个独立 zstd 帧，首尾相接（322 帧 / 423 KB 的会话）；
//   - **一帧不一定只装一条记录**，一个帧里可能连着好几条 JSON 行；
//   - 所以正确做法是：按帧边界逐帧解码，把明文**拼接**起来，最后按行切。
//
// 帧边界用 zstd 魔数（28 B5 2F FD）定位。压缩数据里偶尔会出现同样的字节序列，
// 因此若某个切片解不开，就把边界往后顺延一个再试。
//
// 用法: node zstd_extract.js <源 .zstd> <目标 .jsonl>
const fs = require("fs");
const zlib = require("zlib");

const MAGIC = Buffer.from([0x28, 0xb5, 0x2f, 0xfd]);
const [src, dst] = process.argv.slice(2);
if (!src || !dst) {
  console.error("用法: node zstd_extract.js <源.zstd> <目标.jsonl>");
  process.exit(2);
}

const data = fs.readFileSync(src);
const boundaries = [];
let cursor = data.indexOf(MAGIC);
while (cursor !== -1) {
  boundaries.push(cursor);
  cursor = data.indexOf(MAGIC, cursor + MAGIC.length);
}
if (boundaries.length === 0 || boundaries[0] !== 0) boundaries.unshift(0);
boundaries.push(data.length);

const parts = [];
let index = 0;
let decodeFailures = 0;
while (index < boundaries.length - 1) {
  const start = boundaries[index];
  let decoded = null;
  let usedEnd = null;
  for (let probe = index + 1; probe < boundaries.length; probe += 1) {
    if (probe - index > 8) break; // 连续 8 个边界都解不开，就不再顺延
    try {
      decoded = zlib.zstdDecompressSync(data.subarray(start, boundaries[probe]));
      usedEnd = probe;
      break;
    } catch (error) {
      continue;
    }
  }
  if (decoded === null) {
    decodeFailures += 1;
    index += 1;
    continue;
  }
  parts.push(decoded.toString("utf8"));
  index = usedEnd;
}

const output = parts.join("");
fs.writeFileSync(dst, output);
const lines = output.split("\n").filter((line) => line.trim()).length;
console.log(JSON.stringify({
  src, dst, boundaries: boundaries.length - 2,
  decodedFrames: parts.length, decodeFailures, bytes: output.length, lines,
}));
