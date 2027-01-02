"""Synthetic on-demand engine meters, including the separate zero-cost SKU."""

from catalog.sources.aws import RegionalOffer


def polly_prices() -> RegionalOffer:
    data: RegionalOffer = {
        "offerCode": "AmazonPolly",
        "products": {},
        "terms": {"OnDemand": {}},
    }
    for sku, region, engine, usage, price in (
        (
            "GOV",
            "us-gov-west-1",
            "Standard",
            "UGW1-SynthesizeSpeech-Characters",
            "0.0000048",
        ),
        (
            "STD",
            "us-east-1",
            "Standard",
            "USE1-SynthesizeSpeech-Characters",
            "0.000004",
        ),
        (
            "N",
            "ap-south-1",
            "Neural",
            "APS3-SynthesizeSpeechNeural-Characters",
            "0.000016",
        ),
        (
            "L",
            "us-east-1",
            "Long-Form",
            "USE1-SynthesizeSpeechLongForm-Characters",
            "0.0001",
        ),
        (
            "G",
            "us-east-1",
            "Generative",
            "USE1-SynthesizeSpeechGenerative-Characters",
            "0.00003",
        ),
        (
            "AI",
            "us-east-1",
            "Generative",
            "USE1-ai-SynthesizeSpeechGenerative-Characters",
            "0",
        ),
    ):
        data["products"][sku] = {
            "sku": sku,
            "attributes": {
                "servicecode": "AmazonPolly",
                "regionCode": region,
                "engine": engine,
                "usagetype": usage,
            },
        }
        data["terms"]["OnDemand"][sku] = {
            "offer": {
                "sku": sku,
                "effectiveDate": "2026-10-01T00:00:00Z",
                "priceDimensions": {
                    "character": {
                        "beginRange": "0",
                        "endRange": "Inf",
                        "unit": "Characters",
                        "pricePerUnit": {"USD": price},
                        "appliesTo": [],
                    }
                },
            }
        }
    return data
