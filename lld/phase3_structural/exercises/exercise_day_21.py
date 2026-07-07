"""
Module 3.5: Facade Pattern
Exercises & Solutions
"""

# ============================================================================
# QUIZ SECTION
# ============================================================================

# Q1: What does the Facade pattern provide?
# A) A complex interface to a simple system
# B) A simplified interface to a complex subsystem
# C) Access control to objects
# D) Object creation

# Q2: Does Facade add new functionality?
# A) Yes, lots of new features
# B) No, it simplifies access to existing functionality
# C) Only in Python
# D) It removes functionality

# Q3: How is Facade different from Adapter?
# A) They're the same
# B) Adapter converts interfaces; Facade simplifies a complex system
# C) Facade is more complex
# D) Adapter is for new systems

# ============================================================================
# QUIZ ANSWERS
# ============================================================================
# Q1: B — Facade provides a simple interface to a complex subsystem
# Q2: B — Facade organizes but doesn't add new logic
# Q3: B — Adapter converts; Facade simplifies


# ============================================================================
# EXERCISE 1: Video Converter Facade
# ============================================================================
# Task: Build a VideoConverter facade over:
#   - CodecFactory (selects codec based on format)
#   - AudioMixer (extracts and processes audio)
#   - BitrateReader (reads/adjusts bitrate)
#   - The facade exposes a simple convert(filename, format) method

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 1
# ============================================================================

class CodecFactory:
    def extract(self, filename):
        extension = filename.split(".")[-1]
        print(f"[CodecFactory] Extracting codec for .{extension}")
        return {"codec": extension, "data": f"raw_data_from_{filename}"}

    def get_codec(self, format_type):
        print(f"[CodecFactory] Creating {format_type} codec")
        return f"{format_type}_codec"


class AudioMixer:
    def extract_audio(self, codec_data):
        print(f"[AudioMixer] Extracting audio track")
        return "audio_track"

    def mix(self, audio, target_codec):
        print(f"[AudioMixer] Mixing audio for {target_codec}")
        return "mixed_audio"


class BitrateReader:
    def read(self, codec_data):
        print(f"[BitrateReader] Reading bitrate info")
        return {"bitrate": 4500, "resolution": "1080p"}

    def convert(self, data, target_bitrate):
        print(f"[BitrateReader] Converting to {target_bitrate}kbps")
        return "converted_video_stream"


class VideoConverter:
    def __init__(self):
        self._codec_factory = CodecFactory()
        self._audio_mixer = AudioMixer()
        self._bitrate_reader = BitrateReader()

    def convert(self, filename, target_format, target_bitrate=3000):
        print(f"\n--- Converting {filename} to {target_format} ---")
        source = self._codec_factory.extract(filename)
        target_codec = self._codec_factory.get_codec(target_format)

        audio = self._audio_mixer.extract_audio(source)
        mixed_audio = self._audio_mixer.mix(audio, target_codec)

        bitrate_info = self._bitrate_reader.read(source)
        video_stream = self._bitrate_reader.convert(source, target_bitrate)

        output = f"{filename.split('.')[0]}.{target_format}"
        print(f"[VideoConverter] Saved as {output}")
        return output


# ============================================================================
# EXERCISE 2: Home Theater Facade
# ============================================================================
# Task: Create a HomeTheater facade over:
#   - Amplifier, DVDPlayer, Projector, Screen, Lights
#   - watch_movie(title) sets everything up
#   - end_movie() shuts everything down

# --- YOUR CODE HERE ---


# ============================================================================
# SOLUTION 2
# ============================================================================

class Amplifier:
    def on(self):
        print("[Amp] Turning on")

    def set_volume(self, level):
        print(f"[Amp] Volume set to {level}")

    def off(self):
        print("[Amp] Turning off")


class DVDPlayer:
    def on(self):
        print("[DVD] Turning on")

    def play(self, movie):
        print(f"[DVD] Playing '{movie}'")

    def stop(self):
        print("[DVD] Stopping")

    def off(self):
        print("[DVD] Turning off")


class Projector:
    def on(self):
        print("[Projector] Turning on")

    def wide_screen(self):
        print("[Projector] Widescreen mode")

    def off(self):
        print("[Projector] Turning off")


class TheaterLights:
    def dim(self, level):
        print(f"[Lights] Dimming to {level}%")

    def on(self):
        print("[Lights] Turning on")


class HomeTheater:
    def __init__(self):
        self._amp = Amplifier()
        self._dvd = DVDPlayer()
        self._projector = Projector()
        self._lights = TheaterLights()

    def watch_movie(self, title):
        print(f"\n🎬 Get ready to watch '{title}'...")
        self._lights.dim(10)
        self._projector.on()
        self._projector.wide_screen()
        self._amp.on()
        self._amp.set_volume(7)
        self._dvd.on()
        self._dvd.play(title)

    def end_movie(self):
        print("\n🎬 Shutting down movie...")
        self._dvd.stop()
        self._dvd.off()
        self._amp.off()
        self._projector.off()
        self._lights.on()


def _verify():
    import io
    from contextlib import redirect_stdout

    # Exercise 1: facade returns the converted filename with the target extension
    conv = VideoConverter()
    with redirect_stdout(io.StringIO()):
        assert conv.convert("vacation.avi", "mp4") == "vacation.mp4"
        assert conv.convert("clip.mov", "webm", target_bitrate=2000) == "clip.webm"

    # Exercise 2: watch_movie orchestrates the subsystems (title reaches the DVD player)
    theater = HomeTheater()
    buf = io.StringIO()
    with redirect_stdout(buf):
        theater.watch_movie("Inception")
    out = buf.getvalue()
    assert "Playing 'Inception'" in out, out
    assert "Dimming" in out and "Widescreen" in out, out
    assert "[Amp] Turning on" in out
    # end_movie tears the subsystems back down
    buf = io.StringIO()
    with redirect_stdout(buf):
        theater.end_movie()
    down = buf.getvalue()
    assert "Stopping" in down and "Turning off" in down, down


if __name__ == "__main__":
    print("=== Exercise 1: Video Converter Facade ===")
    converter = VideoConverter()
    converter.convert("vacation.avi", "mp4")
    converter.convert("presentation.mov", "webm", target_bitrate=2000)

    print("\n=== Exercise 2: Home Theater Facade ===")
    theater = HomeTheater()
    theater.watch_movie("The Matrix")
    theater.end_movie()

    _verify()
    print("\n[OK] exercise_day_21.py verification passed")
