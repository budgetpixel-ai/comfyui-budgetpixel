"""Hand-written utility nodes: account/credits, pre-flight cost, media upload, voices."""

import json
import time
from urllib.parse import urlencode

from .client import Client
from .media import image_batch_to_api_values


class BudgetPixelCredits:
    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"refresh": ("BOOLEAN", {"default": True, "tooltip": "Re-fetch on every run."})}}

    @classmethod
    def IS_CHANGED(cls, refresh=True):
        return time.time() if refresh else ""

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("credits",)
    FUNCTION = "fetch"
    CATEGORY = "BudgetPixel/Account"
    DESCRIPTION = "Your BudgetPixel credit balance (GET /v1/account/credits)."

    def fetch(self, refresh=True):
        b = Client().get_json("/account/credits")
        text = "Available: %s credits (monthly %s/%s used, extra %s)" % (
            b.get("total_available"),
            b.get("monthly_used"),
            b.get("monthly_limit"),
            b.get("extra_credits"),
        )
        print("[BudgetPixel] " + text)
        return (text,)


class BudgetPixelCostEstimate:
    """Pre-flight price check so a graph's spend is visible before running it."""

    MODEL_IDS = []  # filled by the pack's __init__ from the loaded schemas

    @classmethod
    def INPUT_TYPES(cls):
        models = cls.MODEL_IDS or ["(no models loaded)"]
        return {
            "required": {
                "model": (models, {}),
                "params_json": (
                    "STRING",
                    {
                        "default": "{}",
                        "multiline": True,
                        "tooltip": "Generation params as JSON, e.g. {\"num_images\": 2, \"size\": \"2K\"} — same fields as the model node.",
                    },
                ),
            }
        }

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("estimate",)
    FUNCTION = "estimate"
    CATEGORY = "BudgetPixel/Account"
    DESCRIPTION = "Estimated credit cost for a generation (POST /v1/cost). Discount-aware for your account."

    def estimate(self, model, params_json):
        try:
            params = json.loads(params_json) if params_json.strip() else {}
        except ValueError as e:
            raise ValueError("params_json is not valid JSON: %s" % e)
        body = {"model": model}
        body.update(params)
        result = Client().post_json("/cost", body)
        credits = result.get("credits", result)
        text = "%s: ~%s credits" % (model, credits)
        print("[BudgetPixel] " + text)
        return (text,)


class BudgetPixelUploadImage:
    """IMAGE → ephemeral upload URL(s) (POST /v1/uploads, 24h). Useful for
    feeding image URLs into string params or for debugging payloads."""

    @classmethod
    def INPUT_TYPES(cls):
        return {"required": {"image": ("IMAGE", {})}}

    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("url",)
    FUNCTION = "upload"
    CATEGORY = "BudgetPixel/Media"
    DESCRIPTION = "Uploads image frame(s) and returns their temporary URL(s), one per line."

    def upload(self, image):
        client = Client()
        values = []
        for i in range(image.shape[0]):
            from .media import tensor_to_png_bytes  # noqa: PLC0415

            values.append(client.upload(tensor_to_png_bytes(image[i]), "upload-%d.png" % i, "image/png"))
        return ("\n".join(values),)


class BudgetPixelVoices:
    """Finds a voice_id for the speech nodes (GET /v1/voices, free)."""

    GENDERS = ["any", "female", "male"]
    AGES = ["any", "teenager", "adult", "middle-aged", "senior"]
    USE_CASES = ["any", "AudioBook", "Dubbing", "General", "CustomerService", "RolePlay", "Education",
                 "Radio", "Live Streaming", "Conversational", "AI Assistants", "Advertisement"]

    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "language": ("STRING", {
                    "default": "English",
                    "tooltip": "The voice's native language, which is its accent, as a name or code "
                               "(English, es, pt-BR, Hindi). Every voice reads any of 120 languages. Empty = any.",
                }),
                "gender": (cls.GENDERS, {"default": "any"}),
                "age": (cls.AGES, {"default": "any"}),
                "use_case": (cls.USE_CASES, {"default": "any", "tooltip": "What the voice is made for."}),
                "words": ("STRING", {
                    "default": "",
                    "tooltip": "Words that must all match the voice's name, description or use, e.g. 'warm narrator'.",
                }),
                "pick": ("INT", {"default": 1, "min": 1, "max": 200, "tooltip": "Which match to output as voice_id (1 = the first)."}),
            }
        }

    RETURN_TYPES = ("STRING", "STRING")
    RETURN_NAMES = ("voice_id", "voices")
    FUNCTION = "search"
    CATEGORY = "BudgetPixel/Audio"
    DESCRIPTION = (
        "Finds a voice for Seed TTS 3.0 (GET /v1/voices, free): about 1,800 voices, each reading any of 120 "
        "languages with the accent of its own native language. Connect voice_id to the speech node's voice_id; "
        "voices lists the matches with links to short samples."
    )

    def search(self, language, gender, age, use_case, words, pick):
        params = {"limit": min(200, max(20, pick))}
        if language.strip():
            params["language"] = language.strip()
        if gender != "any":
            params["gender"] = gender
        if age != "any":
            params["age"] = age
        if use_case != "any":
            params["use_case"] = use_case
        if words.strip():
            params["q"] = words.strip()
        body = Client().get_json("/voices?" + urlencode(params))
        voices = body.get("voices") or []
        if not voices:
            raise ValueError(
                "No voice matches all of that. Clear a filter or use fewer words "
                "(every voice reads any language, so language only picks the accent)."
            )
        if pick > len(voices):
            raise ValueError("Only %d voice(s) match; set pick between 1 and %d." % (len(voices), len(voices)))
        chosen = voices[pick - 1]
        lines = []
        for i, v in enumerate(voices, 1):
            uses = ", ".join(v.get("use_cases") or [])
            lines.append("%d. %s (%s) · %s accent · %s, %s%s%s" % (
                i, v.get("name"), v.get("voice_id"), v.get("language"), v.get("gender"), v.get("age"),
                " · for " + uses if uses else "",
                " · sample: " + v["sample_url"] if v.get("sample_url") else "",
            ))
        text = "%s voice(s) match; using #%d, %s (%s).\n%s" % (
            body.get("total", len(voices)), pick, chosen.get("name"), chosen.get("voice_id"), "\n".join(lines))
        print("[BudgetPixel] voice: %s (%s)" % (chosen.get("name"), chosen.get("voice_id")))
        return (chosen["voice_id"], text)


UTILITY_NODES = {
    "BudgetPixelCredits": ("BudgetPixel Credits", BudgetPixelCredits),
    "BudgetPixelCostEstimate": ("BudgetPixel Cost Estimate", BudgetPixelCostEstimate),
    "BudgetPixelUploadImage": ("BudgetPixel Upload Image", BudgetPixelUploadImage),
    "BudgetPixelVoices": ("BudgetPixel Voices", BudgetPixelVoices),
}
