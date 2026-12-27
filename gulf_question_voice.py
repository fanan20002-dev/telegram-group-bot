"""Offline Saudi-dialect narrator for the Million question bank."""
import io
import wave
from pathlib import Path
import re
import unicodedata

import numpy as np
import onnxruntime as ort
from piper_tts.phonemize_espeak import EspeakPhonemizer


def spoken_text(prompt):
    text=unicodedata.normalize("NFKC",prompt)
    text="".join(ch for ch in text if unicodedata.category(ch) not in ("So","Cf","Sk","Mn"))
    text=re.sub(r"\s+"," ",text).strip()
    forms=(("ما عاصمة ","وش عاصمة "),("أي دولة عاصمتها ","وش الدولة اللي عاصمتها "),
           ("ما اسم ","وش اسم "),("ما اللغة ","وش اللغة "),
           ("ما الحيوان ","وش الحيوان "),("ما الكوكب ","وش الكوكب "),
           ("ما العنصر ","وش العنصر "),("ما الجهاز ","وش الجهاز "),
           ("أي من هذه ","أي من هذي "))
    for before,after in forms:
        if text.startswith(before):
            text=after+text[len(before):];break
    return text


class GulfQuestionVoice:
    def __init__(self, folder, threads=1):
        folder=Path(folder)
        ort.disable_telemetry_events()
        opt=ort.SessionOptions()
        opt.intra_op_num_threads=threads;opt.inter_op_num_threads=1
        opt.enable_cpu_mem_arena=False
        opt.enable_mem_pattern=False
        self.voice=ort.InferenceSession(str(folder/"model.onnx"),sess_options=opt,providers=["CPUExecutionProvider"])
        self.style=np.fromfile(folder/"voices.bin",dtype="<f4").reshape(-1,1,256)
        self.tokens={}
        for row in (folder/"tokens.txt").read_text().splitlines():
            label,number=row.rsplit(" ",1)
            self.tokens[label]=int(number)
        self.phonemizer=EspeakPhonemizer()

    def write(self,prompt):
        text=spoken_text(prompt).replace("،",",").replace("؟","?").replace("؛",";")
        lines=self.phonemizer.phonemize("ar",text)
        audio=[]
        for line in lines:
            if not line:continue
            phonemes="".join(line).replace("dʒ","ʤ")
            phonemes=phonemes.translate(str.maketrans("","","̪ˤ.[]"))
            ids=[self.tokens[ch] for ch in phonemes if ch in self.tokens]
            if not ids:continue
            if len(ids)>250:raise ValueError("Question sentence too long")
            x=np.asarray([[0,*ids,0]],dtype=np.int64)
            pcm=self.voice.run(None,dict(input_ids=x,ref_s=self.style[len(ids)-1],speed=np.asarray([.94],np.float32)))[0].reshape(-1)
            audio.append(pcm)
        if not audio:raise ValueError("No Arabic narration")
        full=np.concatenate(audio)
        peak=max(.01,float(np.max(np.abs(full))))
        pcm=np.int16(np.clip(full*(27000/peak),-30000,30000))
        raw=io.BytesIO()
        with wave.open(raw,"wb") as obj:
            obj.setparams((1,2,24000,0,"NONE","not compressed"));obj.writeframes(pcm.tobytes())
        return raw.getvalue()
