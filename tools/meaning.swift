// Local semantic title retrieval. No service, model download or telemetry calls.
import Foundation
import NaturalLanguage
import Accelerate

struct Entry: Codable { let id: String; let title: String }
func fail(_ message: String) -> Never {
    FileHandle.standardError.write(Data((message+"\n").utf8))
    exit(2)
}
guard let model = NLEmbedding.sentenceEmbedding(for: .english) else {
    fail("English sentence embeddings are unavailable on this Mac.")
}
let args = CommandLine.arguments
let d = model.dimension
func unit(_ text: String) -> [Float]? {
    guard let v = model.vector(for: text) else { return nil }
    let norm = sqrt(v.reduce(0.0) {$0 + $1*$1})
    if norm < 1e-8 { return nil }
    return v.map {Float($0/norm)}
}
guard args.count >= 3 else {fail("Expected build <file> or search <file> <query>")}
let url = URL(fileURLWithPath: args[2])
let header = Data("V1 \(model.revision) \(d)\n".utf8)
let size = d * MemoryLayout<Float>.size + 16
if args[1] == "build" {
    let decoder=JSONDecoder()
    var data=header
    var prev=[String:Data]()
    if let old=try? Data(contentsOf:url), old.starts(with:header), (old.count-header.count)%size==0 {
        for p in stride(from:header.count,to:old.count,by:size) {
            let code=String(decoding:old[p..<(p+16)],as:UTF8.self)
            prev[code]=old.subdata(in:p..<(p+size))
        }
    }
    while let line=readLine() {
        autoreleasepool {
            guard let row=try? decoder.decode(Entry.self,from:Data(line.utf8)),row.id.utf8.count==16 else {return}
            if let cached=prev[row.id] { data.append(cached); return }
            if let v=unit(row.title) {
                data.append(Data(row.id.utf8))
                v.withUnsafeBytes {data.append(contentsOf:$0)}
            }
        }
    }
    try data.write(to:url,options:.atomic)
    print("Indexed \((data.count-header.count)/size) English title vectors.")
} else {
    guard args.count==4, let query=unit(args[3]),let data=try? Data(contentsOf:url),data.starts(with:header),(data.count-header.count)%size==0 else {
        fail("No compatible semantic index. Run python3 bible.py vectors.")
    }
    var results=[(Float,String)]()
    var v = [Float](repeating:0,count:d)
    for p in stride(from:header.count,to:data.count,by:size) {
        let code=String(decoding:data[p..<(p+16)],as:UTF8.self)
        _ = v.withUnsafeMutableBytes {data.copyBytes(to:$0,from:(p+16)..<(p+size))}
        var score:Float=0
        vDSP_dotpr(v,1,query,1,&score,vDSP_Length(d))
        results.append((score,code))
    }
    for (score,id) in results.sorted(by:{$0.0>$1.0}) {print("\(id) \(score)")}
}
