# AWS Spot Price Finder

Looking for cheap compute resources?  
Don't know all of AWS's 1000+ instance types?  
Then this is the script for you!

## Overview

[spotpricer.py](spotpricer.py) queries AWS to find the most cost-effective spot instances that meet your requirements.  
It filters instances by vCPU, memory, clock speed, and price, then displays results sorted by your preferred metric.

## Installation

Install dependencies:

```bash
pip install -r requirements.txt
```

For better output formatting, optionally install:

```bash
pip install tabulate
```

## AWS Configuration

The script uses boto3 and requires [AWS credentials](https://docs.aws.amazon.com/cli/v1/userguide/cli-configure-files.html) configured via:
- Environment variables (`AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`)
- AWS credentials file (`~/.aws/credentials`)
- IAM role (if running on EC2)

Required IAM permissions:
- `ec2:DescribeInstanceTypes`
- `ec2:DescribeSpotPriceHistory`

## Usage

Basic usage (finds instances with the best performance per dollar):

```bash
python spotpricer.py
```

### Common Examples

Find instances with at least 4 vCPUs and 8GB RAM under $0.10/hour:

```bash
python spotpricer.py --cpus 4: --memory 8: --price :0.10
```

Find high-performance instances (3+ GHz per core) sorted by price:

```bash
python spotpricer.py --ghz 3: --sort price
```

Find instances in specific availability zones:

```bash
python spotpricer.py --zones us-east-1a us-east-1b
```

Find ARM-based instances only:

```bash
python spotpricer.py --cpu-arches arm64
```

### Command-Line Options

- `--cpus MIN:MAX` - Number of vCPUs (e.g., `4:` for 4+, `4:8` for 4-8)
- `--memory MIN:MAX` - Memory in GiB (e.g., `:16` for up to 16GB)
- `--ghz MIN:MAX` - Single-core clock speed in GHz
- `--total-ghz MIN:MAX` - Total performance (vCPUs * GHz)
- `--price MIN:MAX` - Price per hour in USD (e.g. `:0.50` for under $0.50/hour)
- `--zones ZONE [ZONE ...]` - Specific availability zones to query
- `--cpu-arches ARCH [ARCH ...]` - Allowed architectures (default: `x86_64`, `arm64`)
- `--limit N` - Maximum number of results (default: 100, 0 for all)
- `--sort {price_per_ghz,price,cpus,memory,ghz,total_ghz}` - Sort order (default: `price_per_ghz`)
- `--burstable` - Include burstable performance instances ([may incur additional charges](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/burstable-credits-baseline-concepts.html))
- `--quiet` - Reduce log output

### Range Filters

Range filters use the format `MIN:MAX`:
- `4:8` - Between 4 and 8 (inclusive)
- `4:` - 4 or more
- `:8` - 8 or less
- `4:4` - Exactly 4

## Output

Example:
```
$ python spotpricer.py --quiet --cpus 4: --memory 8: --price :0.10 --limit 20

Instance Type     Arch      vCPU    GHz    Memory  Zone          $/hour    vCPU*GHz/$
----------------  ------  ------  -----  --------  ----------  --------  ------------
c8gn.xlarge       arm64        4    2.8         8  us-west-2d     0.024         472.6
c8gn.2xlarge      arm64        8    2.8        16  us-west-2d     0.047         472.6
c8gn.4xlarge      arm64       16    2.8        32  us-west-2d     0.095         472.6
c8i-flex.xlarge   x86_64       4    3.9         8  us-west-2c     0.035         439.4
c8i-flex.2xlarge  x86_64       8    3.9        16  us-west-2c     0.073         425.6
c8i.2xlarge       x86_64       8    3.9        16  us-west-2c     0.079         395.9
c8i.xlarge        x86_64       4    3.9         8  us-west-2d     0.04          387.1
m8a.xlarge        x86_64       4    4.5        16  us-west-2b     0.05          362.9
c6a.xlarge        x86_64       4    3.6         8  us-west-2b     0.063         229.3
c6i.xlarge        x86_64       4    3.5         8  us-west-2d     0.067         208.3
c5.xlarge         x86_64       4    3.4         8  us-west-2d     0.066         204.8
m8i-flex.xlarge   x86_64       4    3.9        16  us-west-2d     0.077         201.8
c5a.xlarge        x86_64       4    3.3         8  us-west-2d     0.07          189.9
m6a.xlarge        x86_64       4    3.6        16  us-west-2d     0.077         188
c7i-flex.xlarge   x86_64       4    3.2         8  us-west-2d     0.068         187.4
m6i.xlarge        x86_64       4    3.5        16  us-west-2d     0.075         185.4
m8i.xlarge        x86_64       4    3.9        16  us-west-2d     0.085         183.5
c5ad.xlarge       x86_64       4    3.3         8  us-west-2d     0.072         183.3
c8g.xlarge        arm64        4    2.8         8  us-west-2d     0.064         175.8
c5d.xlarge        x86_64       4    3.4         8  us-west-2b     0.078         174.8
```
