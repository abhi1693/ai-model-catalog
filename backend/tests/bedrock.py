"""A small AWS regional On-Demand price list, including a deliberately incomplete ID."""

from catalog.sources.bedrock import PriceDimension, RegionalOffer, Term


def pricelist(
    region: str = "us-east-1", model: str = "openai.gpt-oss-120b"
) -> RegionalOffer:
    data: RegionalOffer = {
        "offerCode": "AmazonBedrock",
        "products": {},
        "terms": {"OnDemand": {}},
    }
    for i, (key, charge, tier, amount) in enumerate(
        [
            (model, "input-tokens", "standard", "0.00015"),
            (model, "output-tokens", "standard", "0.0006"),
            (model, "input-tokens", "flex", "0.000075"),
            (model, "output-tokens", "flex", "0.0003"),
            (model, "cache-read-tokens", "standard", "0.00003"),
            (model, "cache-write-tokens-30m", "standard", "0.0002"),
            (model, "input-tokens", "global-standard", "0.00001"),
            ("another.model", "input-tokens", "standard", "0.0001"),
        ]
    ):
        sku = f"SKU{i}"
        data["products"][sku] = {
            "sku": sku,
            "attributes": {
                "servicecode": "AmazonBedrock",
                "regionCode": region,
                "usagetype": f"USE1-{key}-mantle-{charge}-{tier}",
                "service_tier": tier,
            },
        }
        data["terms"]["OnDemand"][sku] = {
            "offer": Term(
                sku=sku,
                effectiveDate="2027-01-01T00:00:00Z",
                priceDimensions={
                    "price": PriceDimension(
                        beginRange="0",
                        endRange="Inf",
                        unit="1K tokens",
                        pricePerUnit={"USD": amount},
                    )
                },
            )
        }
    return data
