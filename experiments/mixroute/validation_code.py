"""Small patch tasks. Public smoke vectors differ from the hidden executable oracle."""
from itertools import product
from math import ceil, floor
from calendar import isleap


PATCHES = [
    ("paging","pages.py forgot zero-based pages. For one-based row r>=1 and page size s>0 return zero-based page.",
     dict(page=("r s",((11,10),1),"(r-1)//s"))),
    ("cap","Fix clip(x,lo,hi) for signed integer x. Clamp inclusively to [lo,hi] where lo<=hi.",
     dict(clip=("x lo hi",((-1,0,9),0),"lo if x<lo else hi if x>hi else x"))),
    ("parity","A tile at integer row r and column c is dark iff exactly one coordinate is odd. Return a boolean.",
     dict(dark=("r c",((2,3),True),"r%2!=c%2"))),
    ("elapsed","elapsed.py takes two minutes of day in [0,1439]. Give forward delay less than 24h, zero if equal.",
     dict(delay=("a b",((1439,3),4),"(b-a)%1440"))),
    ("splitpay","Compute one diner's base share in cents from nonnegative bill n split among k>0. "
     "Ignore leftover cents, no floating point.",dict(share=("n k",((23,5),4),"n//k"))),
    ("leap","Fix calendar.py: return boolean for a Gregorian leap year y from 1600 through 2400.",
     dict(leap=("y",((1900,),False),"y%4==0 and (y%100!=0 or y%400==0)"))),
    ("rounding","Integer rounding defect. Round signed integer n divided by positive d to nearest integer, "
     "exact halves away from zero.",dict(nearest=("n d",((-5,2),-3),"(2*n+d)//(2*d) if n>=0 else -((-2*n+d)//(2*d))"))),
    ("window","Sliding windows of size w>0 start every s>0 elements at zero. Count complete windows in n>=0 elements.",
     dict(windows=("n w s",((12,4,3),3),"0 if n<w else 1+(n-w)//s"))),
    ("overnight","active(t,a,b) tests whether minute t is in cyclic interval [a,b) on a 1440-min clock. "
     "Inputs from 0 to 1439, equal endpoints mean empty. Return bool.",
     dict(active=("t a b",((20,1380,60),True),"(t-a)%1440 < (b-a)%1440"))),
    ("billing","Warehouse fee for h>=0 hours. Up to 2 free, then 3 per started 4 hours. Maximum total 17.",
     dict(fee=("h",((7,),6),"0 if h<=2 else 17 if h>22 else 3*((h+1)//4)"))),
    ("zigzag","Two files in an LED controller must agree. Number rows and columns from zero. "
     "Scan left to right on even rows, reverse on odd rows. Given width w>0, implement forward linear index "
     "idx(r,c,w) and inverse column col(i,w). Rows are nonnegative, columns within row.",
     dict(idx=("r c w",((1,1,6),10),"r*w+(w-1-c if r%2 else c)"),
          col=("i w",((10,6),1),"w-1-i%w if (i//w)%2 else i%w"))),
    ("tiers","Tariff bug. Nonnegative u units cost 4 cents each on first 15, 7 each for next 20, 10 each thereafter. "
     "Discount 8 percent of the entire charge when u>=40. Round final cents to nearest, halves up.",
     dict(tariff=("u",((36,),210),"4*u if u<=15 else 60+7*(u-15) if u<=35 else ((200+10*(u-35))*(92 if u>=40 else 100)+50)//100"))),
    ("frame","Serializer.py sends 5 header bytes followed by a payload of n>=0 bytes and the fewest zero pad "
     "bytes to make total length divisible by b>=1. Fix padding.py to return padding length pad and "
     "wire.py to return number of complete blocks blocks. Both take n,b.",
     dict(pad=("n b",((11,8),0),"(-n-5)%b"),blocks=("n b",((11,8),2),"(n+4+b)//b"))),
    ("pairing","Enumerate unordered pairs (i,j) with 0<=i<j<n in lexicographic order, zero-based. "
     "Fix pairrank(i,j,n) for n>=2 without loops.",
     dict(pairrank=("i j n",((1,3,5),5),"i*(2*n-i-1)//2+j-i-1"))),
    ("span","Account for downtime on a linear timeline. Meetings have half-open intervals [a,b),[c,d) "
     "with a<=b and c<=d. Compute length of their union, including disjoint and empty cases.",
     dict(union=("a b c d",((3,8,2,4),6),"b-a+d-c-(0 if b<=c or d<=a else (b if b<d else d)-(a if a>c else c))")))
]


def vectors():
    tests={}
    def add(key,args,fn):
        tests[key]=[(t,fn(*t)) for t in args]
    add("page",product(range(1,45),range(1,9)),lambda r,s:ceil(r/s)-1)
    add("clip",((x,l,h) for x,l,h in product(range(-6,7),repeat=3) if l<=h),lambda x,l,h:max(l,min(x,h)))
    add("dark",product(range(-9,9),repeat=2),lambda r,c:bool((r+c)%2))
    clock=(0,1,20,60,179,679,720,881,1000,1380,1439)
    add("delay",product(clock,repeat=2),lambda a,b:b-a if b>=a else b+1440-a)
    add("share",product(range(33),range(1,10)),lambda n,k:divmod(n,k)[0])
    add("leap",product(range(1600,2401)),isleap)
    add("nearest",product(range(-40,41),range(1,12)),lambda n,d:(-1 if n<0 else 1)*floor(abs(n)/d+.5))
    add("windows",product(range(20),range(1,7),range(1,5)),lambda n,w,s:len(range(0,n-w+1,s)))
    add("active",product(clock,repeat=3),lambda t,a,b:a<=t<b if a<=b else t>=a or t<b)
    add("fee",product(range(75)),lambda h:min(17,3*len(range(2,h,4))))
    for name in ("idx","col"):
        vals=[]
        for w in range(1,12):
            cells=[(r,c) for r in range(8) for c in (range(w) if not r%2 else reversed(range(w)))]
            for i,(r,c) in enumerate(cells):
                vals.append(((r,c,w),i) if name=="idx" else ((i,w),c))
        tests[name]=vals
    def tariff(u):
        charge=sum(4 if i<15 else 7 if i<35 else 10 for i in range(u))
        return floor(charge*.92+.5) if u>=40 else charge
    add("tariff",product(range(140)),tariff)
    add("pad",product(range(50),range(1,12)),lambda n,b:next(k for k in range(b) if not (n+5+k)%b))
    add("blocks",product(range(50),range(1,12)),lambda n,b:ceil((n+5)/b))
    tests["pairrank"]=[((i,j,n),idx) for n in range(2,20) for idx,(i,j) in
                        enumerate((a,b) for a,b in product(range(n),repeat=2) if a<b)]
    add("union",((a,b,c,d) for a,b,c,d in product(range(-3,6),repeat=4) if a<=b and c<=d),
        lambda a,b,c,d:len(set(range(a,b))|set(range(c,d))))
    for _,_,entries in PATCHES:
        for name,(_,smoke,_) in entries.items():
            tests[name]=[(args,value) for args,value in tests[name] if args!=smoke[0]]
    return tests


PRIVATE = vectors()
