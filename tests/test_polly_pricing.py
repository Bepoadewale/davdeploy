"""Polly usage is priced with the container service that may synthesize speech.

Polly's usage has no AWS limit and IAM cannot limit its voice engine, so the estimate allows a
fixed number of characters at the costliest engine the region offers (AWS lists the engines under
different product families, and not every region offers every engine).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from davdeploy.generated_plan_pricing import (
    POLLY_MONTHLY_CHARACTERS_MAX,
    AwsPriceListCatalog,
    PlanPricingError,
)
from test_container_worker_blueprint import _revision, plan

# The real price list's shape in eu-west-1: no long-form or generative engine, and the
# neural engine under another product family.
EU_WEST_1 = {"EU-SynthesizeSpeech-Characters": ("Synthesize Speech", "0.0000040000"),
             "EU-SynthesizeSpeechNeural-Characters": ("AmazonPolly", "0.0000160000")}
US_EAST_1 = {"USE1-SynthesizeSpeech-Characters": ("Synthesize Speech", "0.0000040000"),
             "USE1-SynthesizeSpeechNeural-Characters": ("Synthesize Speech", "0.0000160000"),
             "USE1-SynthesizeSpeechLongForm-Characters": ("Synthesize Speech", "0.0001000000"),
             # Priced at nothing, and not one of the engines DavDeploy estimates with.
             "USE1-ai-SynthesizeSpeechGenerative-Characters": ("Synthesize Speech", "0.0000000000")}


class PollyPriceList:
    def __init__(self, rates: dict[str, tuple[str, str]]):
        self.rates = rates

    def get_products(self, **kwargs):
        assert kwargs["ServiceCode"] == "AmazonPolly"
        region = {item["Field"]: item["Value"] for item in kwargs["Filters"]}["regionCode"]
        products = []
        for usage, (family, price) in self.rates.items():
            sku = usage.replace(":", "-")
            products.append(json.dumps({
                "product": {"sku": sku, "productFamily": family, "attributes": {
                    "regionCode": region, "servicecode": "AmazonPolly", "usagetype": usage}},
                "serviceCode": "AmazonPolly", "publicationDate": "2026-11-11T00:00:00Z",
                "terms": {"OnDemand": {"offer": {"sku": sku, "effectiveDate": "2026-11-01T00:00:00Z",
                                                 "priceDimensions": {"d": {
                                                     "beginRange": "0", "endRange": "Inf", "unit": "Characters",
                                                     "pricePerUnit": {"USD": price}}}}}},
            }))
        return {"PriceList": products}


def test_the_estimate_uses_the_costliest_engine_the_region_offers():
    engine, rate = AwsPriceListCatalog(PollyPriceList(US_EAST_1), cache_ttl_seconds=0).polly_costliest_characters_rate(
        "us-east-1")
    assert (engine, rate.unit_price_usd) == ("long-form", "0.0001000000")
    engine, rate = AwsPriceListCatalog(PollyPriceList(EU_WEST_1), cache_ttl_seconds=0).polly_costliest_characters_rate(
        "eu-west-1")
    assert (engine, rate.unit_price_usd) == ("neural", "0.0000160000")


def test_a_region_without_polly_is_not_priced_at_nothing():
    with pytest.raises(PlanPricingError):
        AwsPriceListCatalog(PollyPriceList({}), cache_ttl_seconds=0).polly_costliest_characters_rate("us-east-1")


def polly_plan() -> dict:
    """The worker blueprint's real plan with the speech grant (a local Terraform plan, us-east-1)."""
    return json.loads((Path(__file__).parent / "fixtures" / "container-worker-polly" / "plan.json").read_text())


def _evidence(document: dict):
    from davdeploy.generated_plan_pricing import (
        TrustedPlanPricingContext,
        _canonical_digest,
        evaluate_generated_plan_pricing,
    )
    from test_generated_plan_pricing import CAPTURED_AT, FakeBatchPriceList
    from test_sqs_plan_pricing import SqsPriceList

    class PriceList:
        def __init__(self):
            self.container, self.queue, self.polly = FakeBatchPriceList(), SqsPriceList(), PollyPriceList(US_EAST_1)

        def get_products(self, **kwargs):
            return {"AWSQueueService": self.queue, "AmazonPolly": self.polly}.get(
                kwargs["ServiceCode"], self.container).get_products(**kwargs)

    revision = _revision()
    trusted = TrustedPlanPricingContext.from_persisted_revision(revision, expected_sha256=_canonical_digest(revision))
    return evaluate_generated_plan_pricing(
        document, trusted_context=trusted, catalog=AwsPriceListCatalog(PriceList(), cache_ttl_seconds=0),
        captured_at=CAPTURED_AT).as_manifest_document()


def test_a_service_that_may_synthesize_speech_has_its_polly_usage_in_the_estimate():
    manifest = _evidence(polly_plan())
    assert manifest["status"] == "COMPLETE", manifest["findings"]
    lines = [line for line in manifest["lines"] if line["description"].startswith("Amazon Polly speech")]
    assert len(lines) == 1
    assert lines[0]["description"] == (
        f"Amazon Polly speech, up to {POLLY_MONTHLY_CHARACTERS_MAX:,} characters a month at the long-form voice rate")
    assert lines[0]["monthly_cost_minor"] == 0 and lines[0]["monthly_cost_max_minor"] == 5000


def test_a_service_without_the_grant_has_no_polly_line():
    manifest = _evidence(plan())
    assert not [line for line in manifest["lines"] if line["description"].startswith("Amazon Polly")]
