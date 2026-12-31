import argparse
from utype.generator import generate

def main():
    p=argparse.ArgumentParser(description='Independent OpenBVE U-TYPE structure generator')
    p.add_argument('alignment',help='BVEParser bve_alignment.txt')
    p.add_argument('config',help='U-TYPE structure JSON')
    p.add_argument('-o','--output',default='output')
    p.add_argument("--route",help="Optional existing CSV route for literal index collision scan")
    args=p.parse_args()
    result=generate(args.alignment,args.config,args.output,args.route)
    print(f'Generated {len(result)} CSV objects, {sum(r["triangles"] for r in result)} triangles')

if __name__=='__main__': main()
