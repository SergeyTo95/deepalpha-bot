use futures_util::StreamExt;
use moss_tts_nano::MossTtsNano;
use std::{io::Write,time::Instant};
#[tokio::main]
async fn main() -> Result<(),Box<dyn std::error::Error>> {
    let base=std::env::args().nth(1).unwrap_or("/opt/moss".into());
    let mut engine=MossTtsNano::builder()
        .model_dir(format!("{base}/models/MOSS-TTS-Nano-100M-ONNX"))
        .codec_dir(format!("{base}/models/MOSS-Audio-Tokenizer-Nano-ONNX"))
        .prompt_audio_path(format!("{base}/velia-preview.wav"))
        .sample_mode("fixed").seed(42).build().await?;
    for (i,text) in ["Привет! Я Ве́лия.","Рада тебя слышать. Чем могу помочь?","Merhaba, sana nasıl yardımcı olabilirim?","Hello, how can I help you?"].iter().enumerate(){
        let start=Instant::now();let mut first=None;let mut pcm=Vec::new();
        let mut stream=engine.synth_stream(text);
        while let Some(chunk)=stream.next().await{
            let samples=chunk?;
            if samples.is_empty(){continue;}
            if samples.len()%2!=0||samples.iter().any(|x|!x.is_finite()){return Err("invalid PCM".into());}
            first.get_or_insert(start.elapsed().as_secs_f64());
            for stereo in samples.chunks_exact(2){
                let mono=((stereo[0]+stereo[1])*0.5).clamp(-1.,1.);
                pcm.extend_from_slice(&((mono*32767.).round() as i16).to_le_bytes());
            }
            if pcm.len()>4*1024*1024-44{return Err("audio too large".into());}
        }
        drop(stream);
        if pcm.len()<24000{return Err("short PCM".into());}
        let secs=pcm.len() as f64/96000.;let elapsed=start.elapsed().as_secs_f64();
        eprintln!("VELIA_RUST_BENCH case={i} first_ms={:.0} total_ms={:.0} audio_s={secs:.3} rtf={:.3}",first.ok_or("empty audio")?*1000.,elapsed*1000.,elapsed/secs);
        // Keep local WAV for listening comparisons; never publish user audio.
        let mut file=std::fs::File::create(format!("/tmp/velia-rust-{i}.wav"))?;
        file.write_all(b"RIFF")?;file.write_all(&(36+pcm.len() as u32).to_le_bytes())?;
        file.write_all(b"WAVEfmt ")?;file.write_all(&16u32.to_le_bytes())?;
        file.write_all(&1u16.to_le_bytes())?;file.write_all(&1u16.to_le_bytes())?;
        file.write_all(&48000u32.to_le_bytes())?;file.write_all(&96000u32.to_le_bytes())?;
        file.write_all(&2u16.to_le_bytes())?;file.write_all(&16u16.to_le_bytes())?;
        file.write_all(b"data")?;file.write_all(&(pcm.len() as u32).to_le_bytes())?;file.write_all(&pcm)?;
    }
    Ok(())
}
