"""Questions about little programs, made anew for every seed; the right answer is not written down but computed by running the same thing here.
make(seed, each) gives (kind, question, choices, right letter)."""
import random
def make(seed=1,each=3):
    R=random.Random(seed); out=[]
    def add(q,truth,near):
        t=str(truth); opts=[t]
        for n in near:
            if str(n) not in opts and len(opts)<4: opts.append(str(n))
        k=1
        while len(opts)<4:
            if str(truth+k if isinstance(truth,int) else t+"x"*k) not in opts: opts.append(str(truth+k if isinstance(truth,int) else t+"x"*k))
            k+=1
        R.shuffle(opts); out.append(("program",q,opts,"ABCD"[opts.index(t)]))
    for _ in range(each):
        n,m=R.randint(4,7),R.randint(2,4)
        s=0
        for i in range(1,n+1):
            if i%m: s+=i*i
        add(f"What is the output of this program?\nint s = 0;\nfor (int i = 1; i <= {n}; i++) {{\n  if (i % {m} != 0) s += i * i;\n}}\nprintf(\"%d\", s);",s,[s+m*m,s-1,sum(i*i for i in range(1,n+1))])
        def f(x): return 1 if x<=1 else f(x-1)+2*f(x-2)
        n=R.randint(4,7); t=f(n); add(f"int f(int n) {{\n  if (n <= 1) return 1;\n  return f(n - 1) + 2 * f(n - 2);\n}}\nWhat does f({n}) return?",t,[f(n-1),t+2,2*t-1])
        x=R.randint(120,980); y,v=x,0
        while y: v=v*10+y%10; y//=10
        z=v-x; add(f"What does the following code print?\nx = {x}\ny, v = x, 0\nwhile y > 0:\n    v = v * 10 + y % 10\n    y //= 10\nprint(v - x)",z,[-z if z else 9,v,x])
        a=[R.randint(1,9) for _ in range(5)]; b=a[:]
        for i in range(1,5): b[i]+=b[i-1]
        add(f"a = {a}\nfor i in range(1, 5):\n    a[i] += a[i - 1]\nprint(a[3])\nWhat is printed?",b[3],[b[4],b[2],a[3]+a[2]])
        n=R.randint(3,6); c=sum(1 for i in range(n) for j in range(i,n) if (i+j)%2==0)
        add(f"How many times is \"x\" printed?\nfor (i = 0; i < {n}; i++)\n  for (j = i; j < {n}; j++)\n    if ((i + j) % 2 == 0)\n      printf(\"x\");",c,[c+1,n*n//2,n*(n+1)//2])
        n=R.randint(20,90); k,c=n,0
        while k!=1 and c<40: k=k//2 if k%2==0 else k+1; c+=1
        add(f"Consider the pseudo code:\nInteger n = {n}, c = 0\nwhile (n is not equal to 1)\n  if (n mod 2 is equal to 0) n = n / 2\n  else n = n + 1\n  c = c + 1\nend while\nPrint c\nWhat will be the output?",c,[c-1,c+1,c+2])
        w=R.choice(["maple","forest","branch","willow","garden"]); i,j=R.randint(0,2),R.randint(3,5); t=(w[::-1][i:j]+w[i]).upper()
        add(f"What is the output?\ns = \"{w}\"\nprint((s[::-1][{i}:{j}] + s[{i}]).upper())",t,[(w[i:j]+w[i]).upper(),(w[::-1][i:j+1]).upper(),t[::-1]])
        p,q=R.randint(9,60),R.randint(3,30); t=(p&q)+(p^q)*2
        add(f"What will be the value of r?\nint p = {p}, q = {q};\nint r = (p & q) + (p ^ q) * 2;",t,[(p|q)+(p^q),(p&q)*2+(p^q),t+2])
        a=R.sample(range(1,30),5); b=a[:]
        for i in range(2):
            for j in range(4-i):
                if b[j]>b[j+1]: b[j],b[j+1]=b[j+1],b[j]
        def sh(v): return " ".join(map(str,v))
        c1=a[:]
        for j in range(4):
            if c1[j]>c1[j+1]: c1[j],c1[j+1]=c1[j+1],c1[j]
        add(f"What does the array {sh(a)} look like after two passes of bubble sort (ascending)?",sh(b),[sh(sorted(a)),sh(c1),sh(sorted(a)[:3]+sorted(a)[3:][::-1])])
        n=R.randint(2,5)
        def g(n): return 0 if n==0 else n%3+g(n-1) if n%2 else n+g(n-2)
        n+=6; t=g(n); add(f"static int g(int n) {{\n  if (n == 0) return 0;\n  if (n % 2 == 1) return n % 3 + g(n - 1);\n  return n + g(n - 2);\n}}\nWhat is the value returned for input {n}?",t,[t+3,t-2,t+n])
        st=[];
        ops=[]
        for _i in range(3): v=R.randint(1,9); ops.append(f"push({v})"); st.append(v)
        x=st.pop(); y=st.pop(); st.append(x*y); ops+=["push(pop() * pop())"]; v=R.randint(1,9); st.append(v); ops.append(f"push({v})"); x=st.pop(); y=st.pop(); st.append(y-x); ops+=["x = pop(); y = pop(); push(y - x)"]
        add("A stack is empty at first. What is on top after these steps?\n"+"\n".join(ops),st[-1],[-st[-1],st[-1]+v,st[0]])
        i=R.randint(2,6); r=i; r+=1; t=(i)+(r+1); add(f"int i = {i};\nint a = i++;\nint b = ++i;\nWhat is a + b?",t,[t-1,t+1,2*i])
    return out
