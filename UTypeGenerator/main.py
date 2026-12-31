import argparse
from utype.generator import generate

def main():
    p=argparse.ArgumentParser(description='Independent OpenBVE U-TYPE structure generator')
    p.add_argument('alignment',help='BVEParser bve_alignment.txt')
    p.add_argument('config',help='U-TYPE structure JSON')
    p.add_argument('-o','--output',default='output')
    p.add_argument("--route",help="Optional existing CSV route for literal index collision scan")
    modes=p.add_mutually_exclusive_group()
    modes.add_argument("--composite",action="store_true")
    modes.add_argument("--box",action="store_true",help="Generate hollow BOX instead of U-TYPE")
    args=p.parse_args()
    if args.composite:
        from utype.composite import generate_composite
        result=generate_composite(args.alignment,args.config,args.output,args.route)
    elif args.box:
        from utype.box_generator import generate_box
        result=generate_box(args.alignment,args.config,args.output,args.route)
    else:
        result=generate(args.alignment,args.config,args.output,args.route)
    print(f'Generated {len(result)} CSV objects, {sum(r["triangles"] for r in result)} triangles')

if __name__=='__main__': main()
