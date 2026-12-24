(() => {
  const format = 'audio/webm;codecs=opus';
  const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

  function encode(blob) {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(reader.result.split(',', 2)[1]);
      reader.onerror = reject;
      reader.readAsDataURL(blob);
    });
  }

  function speechText(message) {
    const words = (message.content || '')
      .replace(/```[\s\S]*?```/g, ' Code is in the chat. ')
      .replace(/!?\[([^\]]+)\]\([^)]*\)/g, '$1')
      .replace(/^[#>*-]+\s+/gm, '')
      .replace(/[`*_~]/g, '')
      .replace(/\s+/g, ' ').trim();
    if (words.length <= 950) return words;
    const stop = words.lastIndexOf('. ', 950);
    return words.slice(0, stop > 500 ? stop + 1 : 950) + ' The rest is in the chat.';
  }

  window.createVoiceConversation = ({ api, kind, panel, status, transcript, subtitle, interruptButton, busy, submit, refresh, sync }) => {
    let session;
    function update(phase, words = '') {
      panel.hidden = false;
      status.textContent = phase;
      transcript.textContent = words;
      interruptButton.hidden=phase!=='Speaking…';
      refresh();
    }

    function releaseMic(turn) {
      clearInterval(turn.timer);
      if (turn.recorder?.state === 'recording') turn.recorder.stop();
      turn.stream?.getTracks().forEach(track => track.stop());
      turn.stream = null;
      turn.input?.disconnect();
      turn.input = null;
    }

    function end(message = '') {
      const active = session;
      session = null;
      if (active) {
        releaseMic(active);
        if (active.output) {
          active.output.stop();
          active.output = null;
        }
        active.context?.close().catch(() => {});
      }
      if (message) update(message);
      else panel.hidden = true;
      refresh();
    }

    async function speak(turn, words) {
      if (!words || session !== turn) return;
      update('Speaking…', words);
      const data = await api.chat_speak_reply(words);
      if (session !== turn) return;
      const bytes = Uint8Array.from(atob(data), character => character.charCodeAt(0));
      const buffer = await turn.context.decodeAudioData(bytes.buffer);
      if (session !== turn) return;
      await new Promise(resolve => {
        const output = turn.context.createBufferSource();
        output.buffer = buffer;
        output.connect(turn.context.destination);
        output.onended = resolve;
        turn.output = output;
        output.start();
      });
      turn.output = null;
    }

    async function answer(turn, audio) {
      update('Transcribing locally…');
      const data = await encode(audio);
      if (session !== turn) return;
      const words = (await api.chat_dictate(data,true)).trim();
      if (session !== turn) return;
      if (!words) {
        await listen(turn);
        return;
      }
      const before = await api.chat_status(kind);
      if (session !== turn) return;
      update('Waiting for Chat…', words);
      const result = await submit(words);
      if (session !== turn) return;
      if (result==='Choose generation models.') {
        end('Choose the generation models to continue.');
        return;
      }
      if (!['Added to Tasks.', 'Chat replied.'].includes(result)) {
        end(result || 'Chat did not send that request.');
        return;
      }
      const deadline = Date.now() + 45 * 60 * 1000;
      let announced = false, spokenPrefix='';
      while (session === turn && Date.now() < deadline) {
        const state = await api.chat_status(kind);
        if (session !== turn) return;
        if (before.active && state.active !== before.active) {
          end();
          return;
        }
        const reply = state.messages.slice(before.messages.length).findLast(item => item.role === 'assistant');
        if (reply && !state.running && !state.creative?.running) {
          const remaining=reply.content?.startsWith(spokenPrefix)?reply.content.slice(spokenPrefix.length):reply.content;
          await speak(turn, speechText({content:remaining}));
          if (session === turn) {await sync();await listen(turn);}
          return;
        }
        if (state.creative?.running && !announced) {
          announced = true;
          await speak(turn, 'I started the generation task. You can follow its progress in Chat.');
          if (session === turn) update('Generating…', words);
          continue;
        }
        if (session === turn && announced) update('Generating…', words);
        if(state.running&&state.partial?.startsWith(spokenPrefix)&&spokenPrefix.length<900){
          const tail=state.partial.slice(spokenPrefix.length);
          const sentence=tail.match(/^([^`]{24,400}?[.!?])(?:\s|$)/u)?.[1];
          if(sentence){spokenPrefix+=sentence;await speak(turn,speechText({content:sentence}));continue;}
        }
        if (!state.running && !state.creative?.running) {
          end(state.creative?.message || state.message || 'Chat ended without a reply.');
          return;
        }
        await delay(140);
      }
      if (session === turn) end('Voice mode stopped waiting. You can follow the task in Chat.');
    }

    async function listen(turn) {
      if (session !== turn) return;
      if (busy()) {
        end('Chat is busy. Start voice mode again when the current task finishes.');
        return;
      }
      update('Opening microphone…');
      const stream = await navigator.mediaDevices.getUserMedia({ audio: {echoCancellation: true, noiseSuppression: true} });
      if (session !== turn) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      turn.stream = stream;
      for (const track of stream.getAudioTracks()) {
        track.addEventListener('ended', () => {
          if (session === turn && turn.stream === stream) end('The microphone disconnected.');
        }, {once: true});
      }
      turn.input = turn.context.createMediaStreamSource(stream);
      const analyser = turn.context.createAnalyser();
      turn.input.connect(analyser);
      const samples = new Float32Array(analyser.fftSize);
      const recorder = turn.recorder = new MediaRecorder(stream, {mimeType: format});
      const chunks = [];
      let heard = false, lastSound = 0, samplesWithSpeech = 0;
      const start = performance.now();
      recorder.ondataavailable = event => {if (event.data.size) chunks.push(event.data);};
      recorder.onerror = () => {if (session === turn) end('The microphone could not record.');};
      recorder.onstop = async () => {
        releaseMic(turn);
        if (session !== turn) return;
        try {
          if (heard && chunks.length) await answer(turn, new Blob(chunks, {type: format}));
          else await listen(turn);
        } catch (error) {if (session === turn) end(error.message || String(error));}
      };
      recorder.start();
      update('Listening…');
      subtitle.textContent = 'Speak, then pause to send. Voice mode listens again after the reply.';
      turn.timer = setInterval(() => {
        if (session !== turn || recorder.state !== 'recording') return;
        analyser.getFloatTimeDomainData(samples);
        const now = performance.now();
        const level = Math.sqrt(samples.reduce((sum, sample) => sum + sample * sample, 0) / samples.length);
        if (level >= .015) {
          lastSound = now;
          if (++samplesWithSpeech >= 3) heard = true;
        } else if (!heard) samplesWithSpeech = 0;
        if ((heard && now - lastSound > 600) || now - start > 25000) recorder.stop();
      }, 40);
    }

    const controls={
      get active() {return !!session;},
      get speaking() {return !!session&&status.textContent==='Speaking…';},end,
      async interrupt() {
        const turn=session;if(!turn)return;
        end();
        try{
          const state=await api.chat_status(kind);
          if(state.running&&typeof api.chat_cancel==='function')await api.chat_cancel(kind);
          const deadline=Date.now()+6000;
          do {
            await sync();
            if(session)return;
            if(!busy()){await controls.toggle();return;}
            await delay(100);
          }while(Date.now()<deadline);
          if(!session)end('Chat is finishing its current task. Start voice mode when it is ready.');
        }catch(error){if(!session)end(error.message||String(error));}
      },
      async toggle() {
        if (session) {
          end();
          return;
        }
        if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder?.isTypeSupported(format) || !window.AudioContext) {
          end('Voice mode is unavailable in this browser.');
          return;
        }
        const turn = session = {};
        update('Opening voice conversation…');
        try {
          turn.context = new AudioContext();
          await turn.context.resume();
          await listen(turn);
        } catch (error) {if (session === turn) end(error.message || String(error));}
      },
    };
    return controls;
  };
})();
