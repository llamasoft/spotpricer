import argparse
import collections
import datetime
import json
import logging
import pathlib
import sys
import tempfile
import time

import boto3

logging.basicConfig(
    stream=sys.stderr,
    level=logging.INFO,
    format="[%(asctime)s][%(levelname)s][%(name)s] %(message)s",
)
log = logging.getLogger(__name__)


class RangeFilter:
    """Checks if a value falls in a min:max range."""
    def __init__(self, minmax: str, value_type: type):
        if not minmax:
            minmax = ""
        min_str, _, max_str = minmax.partition(":")
        self.min = value_type(min_str) if min_str else None
        self.max = value_type(max_str) if max_str else None

    def contains(self, value):
        if value is None:
            return False
        if self.min is not None and value < self.min:
            return False
        if self.max is not None and value > self.max:
            return False
        return True


class InstanceInfo:
    def __init__(self, description: dict):
        self.name = description["InstanceType"]
        self.cpus = description["VCpuInfo"]["DefaultVCpus"]
        self.ghz = description["ProcessorInfo"].get("SustainedClockSpeedInGhz", 2.0)
        self.burstable = description["BurstablePerformanceSupported"]
        self.arch = description["ProcessorInfo"]["SupportedArchitectures"][0]
        self.memory_mb = description["MemoryInfo"]["SizeInMiB"]
        self.price = None
        self.zone = None

    @property
    def memory(self):
        return self.memory_mb / 1024

    @property
    def total_ghz(self):
        return self.cpus * self.ghz

    @property
    def ghz_per_dollar(self):
        if not self.price:
            return 0
        return self.total_ghz / self.price


parser = argparse.ArgumentParser()
parser.add_argument(
    "--cpus",
    help="Number of CPUs (min:max)"
)
parser.add_argument(
    "--memory",
    metavar="GB",
    help="Amount of memory in GiB (min:max)"
)
parser.add_argument(
    "--ghz",
    help="Single-core performance in GHz (min:max)"
)
parser.add_argument(
    "--total-ghz",
    help="Total system performance in GHz (min:max)"
)
parser.add_argument(
    "--price",
    metavar="PER_HOUR",
    help="Price in $/hour (max or min:max)"
)
parser.add_argument(
    "--zones",
    nargs="+",
    help="Availability zones for pricing (wildcards allowed)"
)
parser.add_argument(
    "--cpu-arches",
    nargs="+",
    default=["x86_64", "arm64"],
    metavar="ARCH",
    help="Allowed CPU architectures"
)
parser.add_argument(
    "--limit",
    default=100,
    type=int,
    help="Limit number of returned results (0: show all)"
)
parser.add_argument(
    "--quiet",
    action="store_true",
    help="Reduce log output"
)
parser.add_argument(
    "--burstable",
    action="store_true",
    help="Include burstable performance instance types (may incur extra charges)",
)
parser.add_argument(
    "--sort",
    choices=["price_per_ghz", "price", "cpus", "memory", "ghz", "total_ghz"],
    default="price_per_ghz",
    help="Sort order for output results, default is price per total GHz",
)
args = parser.parse_args()

# For price only, if not in min:max form, assume the value is the max price.
if args.price and ":" not in args.price:
    args.price = ":" + args.price

# Parse these early so we can fail quickly if formatted incorrectly.
cpu_range = RangeFilter(args.cpus, int)
memory_range = RangeFilter(args.memory, float)
ghz_range = RangeFilter(args.ghz, float)
total_ghz_range = RangeFilter(args.total_ghz, float)
price_range = RangeFilter(args.price, float)

if args.quiet:
    logging.getLogger().setLevel(logging.ERROR)

client = boto3.client("ec2")


# region Fetch Instance Types

# Fetching instance descriptions is quite slow, so cache the results if possible.
cache_path = pathlib.Path(tempfile.gettempdir()) / "aws-spot-inst-types.json"
cache_ttl = 60 * 60 * 24 * 7

def get_instance_descriptions() -> list:
    if cache_path.exists() and cache_path.stat().st_mtime > time.time() - cache_ttl:
        with open(cache_path) as f:
            return json.load(f)
    log.info("Fetching AWS instance type descriptions")
    pager = client.get_paginator("describe_instance_types")
    desc_pages = pager.paginate(
        Filters=[{"Name": "supported-usage-class", "Values": ["spot"]}]
    )
    descriptions = [
        desc
        for page in desc_pages
        for desc in page["InstanceTypes"]
    ]
    try:
        with open(cache_path, "w") as f:
            json.dump(descriptions, f)
    except Exception as ex:
        log.warning("Failed to update instance type description cache", exc_info=ex)
    return descriptions

instances = {
    info.name: info
    for info in [
        InstanceInfo(desc)
        for desc in get_instance_descriptions()
    ]
}
log.info(f"Loaded {len(instances)} instance type descriptions")

instances = {
    name: info
    for name, info in instances.items()
    if (
        cpu_range.contains(info.cpus)
        and memory_range.contains(info.memory)
        and ghz_range.contains(info.ghz)
        and total_ghz_range.contains(info.total_ghz)
        and info.arch in args.cpu_arches
        and (args.burstable or not info.burstable)
    )
}
if instances:
    log.info(f"Including {len(instances)} matching instance types")
else:
    log.warning("No instance types match the requested filters")
    sys.exit(1)


# region Fetch Spot Prices
end_time = datetime.datetime.now(datetime.timezone.utc)
start_time = end_time - datetime.timedelta(hours=1)
filters = [{"Name": "product-description", "Values": ["Linux/UNIX (Amazon VPC)", "Linux/UNIX"]}]
if args.zones:
    filters.append({"Name": "availability-zone", "Values": args.zones})

# Capture the latest price per {instance_type, zone}
zonal_prices = collections.defaultdict(dict)

log.info("Fetching AWS spot price history")
pager = client.get_paginator("describe_spot_price_history")
for page in pager.paginate(
    InstanceTypes=list(instances),
    Filters=filters,
    StartTime=start_time,
    EndTime=end_time,
):
    for hist in page["SpotPriceHistory"]:
        itype = hist["InstanceType"]
        zone = hist["AvailabilityZone"]
        if zone in zonal_prices[itype]:
            continue
        zonal_prices[itype][zone] = float(hist["SpotPrice"])

# Set the instance price based on the lowest across all zones
for itype, prices in zonal_prices.items():
    for zone, price in prices.items():
        if instances[itype].price is None or price < instances[itype].price:
            instances[itype].price = price
            instances[itype].zone = zone


# region Display Results

# Remove any results that lack a price or are outside the price range.
results = [
    inst
    for inst in instances.values()
    if price_range.contains(inst.price)
]

# Sort by total GHz per dollar, descending
sort_fns = {
    "price": lambda inst: (round(inst.price, 3), -inst.ghz_per_dollar),
    "price_per_ghz": lambda inst: (-round(inst.ghz_per_dollar), inst.price),
    "cpus": lambda inst: (inst.cpus, round(inst.price, 3), -inst.ghz_per_dollar),
    "memory": lambda inst: (inst.memory, round(inst.price, 3), -inst.ghz_per_dollar),
    "ghz": lambda inst: (inst.ghz, round(inst.price, 3), -inst.ghz_per_dollar),
    "total_ghz": lambda inst: (round(inst.total_ghz), round(inst.price, 3), -inst.ghz_per_dollar),
}
results.sort(key=sort_fns[args.sort])
if args.limit > 0:
    results = results[:args.limit]

try:
    from tabulate import tabulate
except ImportError:
    # It's better than nothing.  Just pipe it into `column -t`.
    def tabulate(table, headers):
        rtn = "\t".join(headers) + "\n"
        for row in table:
            rtn += "\t".join([str(col) for col in row]) + "\n"
        return rtn

headers = ["Instance Type", "Arch", "vCPU", "GHz", "Memory", "Zone", "$/hour", "vCPU*GHz/$"]
table = [
    [
        inst.name,
        inst.arch,
        inst.cpus,
        inst.ghz,
        round(inst.memory, 1),
        inst.zone,
        round(inst.price, 3),
        round(inst.ghz_per_dollar, 1),
    ]
    for inst in results
]
if not args.quiet:
    print()
print(tabulate(table, headers=headers))
