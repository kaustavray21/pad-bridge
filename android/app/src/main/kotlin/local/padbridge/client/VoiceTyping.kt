package local.padbridge.client

import android.content.Context
import android.content.Intent
import android.os.Bundle
import android.speech.RecognitionListener
import android.speech.RecognizerIntent
import android.speech.SpeechRecognizer

/** What the small keyboard shows while it listens; [heard] is not typed yet. */
data class Voice(val heard: String = "")

/** At most this many characters in one message to the PC. */
const val MAX_SPOKEN = 32

/** Recognised speech as the PC can type it: plain quotes and dashes, in short pieces, with a space after it. */
fun spokenText(heard: String): List<String> {
    val plain = heard.trim().replace('’', '\'').replace('‘', '\'').replace('“', '"').replace('”', '"')
        .replace('–', '-').replace('—', '-').replace("…", "...").replace(Regex("\\s+"), " ")
    return if (plain.isEmpty()) emptyList() else "$plain ".chunked(MAX_SPOKEN)
}

/**
 * Voice typing with this tablet's microphone and Android's own speech recognition. It listens to
 * one phrase, types it on the PC, and stops. Main thread only.
 */
class VoiceTyping(
    private val context: Context,
    private val onState: (Voice?) -> Unit,
    private val onText: (String) -> Unit,
    private val onProblem: (String) -> Unit,
) {
    private var recognizer: SpeechRecognizer? = null

    fun start() {
        if (recognizer != null) return
        if (!SpeechRecognizer.isRecognitionAvailable(context)) return onProblem("This device has no speech recognition")
        val r = SpeechRecognizer.createSpeechRecognizer(context)
        recognizer = r
        r.setRecognitionListener(Listener(r))
        r.startListening(
            Intent(RecognizerIntent.ACTION_RECOGNIZE_SPEECH)
                .putExtra(RecognizerIntent.EXTRA_LANGUAGE_MODEL, RecognizerIntent.LANGUAGE_MODEL_FREE_FORM)
                .putExtra(RecognizerIntent.EXTRA_PARTIAL_RESULTS, true),
        )
        onState(Voice())
    }

    /** The user is done speaking: what was said so far is still typed. */
    fun finish() {
        recognizer?.stopListening()
    }

    /** The keyboard is gone: nothing more is heard or typed. */
    fun cancel() {
        val r = recognizer ?: return
        recognizer = null
        r.destroy() // also stops listening
        onState(null)
    }

    private inner class Listener(private val of: SpeechRecognizer) : RecognitionListener {
        private fun best(results: Bundle?) = results?.getStringArrayList(SpeechRecognizer.RESULTS_RECOGNITION)?.firstOrNull().orEmpty()

        override fun onPartialResults(partial: Bundle?) {
            if (recognizer === of) best(partial).takeIf { it.isNotEmpty() }?.let { onState(Voice(it)) }
        }

        override fun onResults(results: Bundle?) {
            if (recognizer !== of) return
            val text = best(results)
            cancel()
            spokenText(text).forEach(onText)
        }

        override fun onError(error: Int) {
            if (recognizer !== of) return
            cancel()
            when (error) {
                SpeechRecognizer.ERROR_NO_MATCH, SpeechRecognizer.ERROR_SPEECH_TIMEOUT -> onProblem("Nothing was understood")
                SpeechRecognizer.ERROR_NETWORK, SpeechRecognizer.ERROR_NETWORK_TIMEOUT -> onProblem("Speech recognition needs the internet")
                SpeechRecognizer.ERROR_INSUFFICIENT_PERMISSIONS -> onProblem("Speech recognition may not use the microphone")
                else -> onProblem("Speech recognition failed ($error)")
            }
        }

        override fun onReadyForSpeech(params: Bundle?) = Unit
        override fun onBeginningOfSpeech() = Unit
        override fun onRmsChanged(rmsdB: Float) = Unit
        override fun onBufferReceived(buffer: ByteArray?) = Unit
        override fun onEndOfSpeech() = Unit
        override fun onEvent(eventType: Int, params: Bundle?) = Unit
    }
}
