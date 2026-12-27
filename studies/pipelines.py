"""Original two-module Node tasks. No installation, network or model needed to preflight."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Task:
    name: str
    description: str
    left: str
    right: str
    visible: tuple[str, ...]
    withheld: tuple[str, ...]


TASKS = [
    Task(
        "coverage",
        """A(list) takes half-open integer intervals [start,end]. Drop empty or reversed
ranges, sort and coalesce overlaps and touching endpoints. Return fresh pairs.
B(merged,start,end) returns all nonempty uncovered intervals in the chosen half-open
window, ordered, given the valid output of A. Never mutate inputs.""",
        """xs => {
  const out = [];
  for (const [a,b] of [...xs].sort((x,y)=>x[0]-y[0])) {
    if (a>=b) continue;
    const p=out.at(-1);
    if (p && a<=p[1]) p[1]=Math.max(b,p[1]);
    else out.push([a,b]);
  }
  return out;
}""",
        """(xs, a, b) => {
  const out=[];
  for (const [i,j] of xs) {
    if (a>=b) break;
    if (a<i) out.push([a,Math.min(i,b)]);
    a=Math.max(a,j);
  }
  if (a<b) out.push([a,b]);
  return out;
}""",
        (
            "eq(A([[4,8],[0,4],[2,3]]),[[0,8]])",
            "eq(B([[3,7]],0,10),[[0,3],[7,10]])",
            "eq(B(A([[4,6],[2,5]]),1,6),[[1,2]])",
        ),
        (
            "eq(B(A([]),-2,3),[[-2,3]])",
            "eq(B(A([[-9,1],[5,12]]),0,8),[[1,5]])",
            "eq(A([[3,0],[-4,-2],[-2,-2],[-7,-3]]),[[-7,-2]])",
            "eq(B([[5,12]],0,2),[[0,2]])",
            "eq(B([[0,4]],2,2),[])",
            "const xs=[[5,8],[3,6]];const r=A(xs);r[0][1]=9;eq(xs,[[5,8],[3,6]])",
        ),
    ),
    Task(
        "paths",
        r"""A(s) splits a dotted key into segments. A backslash quotes the following
character, whatever it is. A final unmatched backslash is literal. Preserve empty segments.
B(parts) serializes a nonempty array of strings canonically, escaping only literal dots
and backslashes with a backslash, and separating segments with dots.""",
        r"""s => {
  const out=[''];
  for(let i=0;i<s.length;i++){
    if(s[i]==='.') out.push('');
    else out[out.length-1]+=s[i]==='\\' && i+1<s.length?s[++i]:s[i];
  }
  return out;
}""",
        r"""xs => xs.map(s=>s.replace(/[.\\]/g,'\\$&')).join('.')""",
        (
            r"eq(A('a.b\\.c'),['a','b.c'])",
            r"eq(B(['a.b','c']),'a\\.b.c')",
            r"eq(A(B(['a','b.c'])),['a','b.c'])",
        ),
        (
            r"eq(A(''),[''])",
            r"eq(A('a.\\x.\\'),['a','x','\\'])",
            r"eq(A('..a.'),['','','a',''])",
            r"eq(B(['.','\\','.']),'\\..\\\\.\\.')",
            r"const xs=['','☀\\.','a',''];eq(A(B(xs)),xs)",
            r"eq(B(A('a\\b.\\q.e')),'ab.q.e')",
        ),
    ),
    Task(
        "credits",
        """A(n,weights) apportions n nonnegative integer cents proportionally among
nonnegative integer weights. Use floors, then give one leftover cent at a time to the
largest fractional remainders, ties by lower input index. Throw RangeError if total
weight is zero. Inputs and products are safe integers. B(values) returns transfers
[from,to,cents] that settle balances to zero. Negative balances pay positives. Take
both debtors and creditors in original index order, settling the largest possible
amount each step. Throw RangeError on a nonzero sum. No mutations.""",
        """(n,w) => {
  const s=w.reduce((a,b)=>a+b,0);
  if (!s) throw new RangeError();
  const out=w.map(x=>Math.floor(x*n/s));
  const order=w.map((x,i)=>[x*n%s,i]).sort((a,b)=>b[0]-a[0]);
  const left=n-out.reduce((a,b)=>a+b,0);
  for (let i=0;i<left;i++) out[order[i][1]]++;
  return out;
}""",
        """vals => {
  const v=vals.slice(), r=[];
  if(v.reduce((a,b)=>a+b,0)) throw new RangeError();
  let i=0,j=0;
  for(;;){
    while(i<v.length && v[i]>=0)i++;
    while(j<v.length && v[j]<=0)j++;
    if(i>=v.length)return r;
    const x=Math.min(-v[i],v[j]);v[i]+=x;v[j]-=x;r.push([i,j,x]);
  }
}""",
        (
            "eq(A(10,[1,1,1]),[4,3,3])",
            "eq(B([-2,1,1]),[[0,1,1],[0,2,1]])",
            "eq(B([-7,...A(7,[1,2])]),[[0,1,2],[0,2,5]])",
        ),
        (
            "eq(A(4,[0,2,3,2]),[0,1,2,1])",
            "throws(()=>A(4,[0,0]),RangeError)",
            "eq(A(0,[1,2]),[0,0])",
            "throws(()=>B([1,-2]),RangeError)",
            "eq(B([0,3,-5,3,-1]),[[2,1,3],[2,3,2],[4,3,1]])",
            "const v=Object.freeze([2,0,-2]);eq(B(v),[[2,0,2]])",
        ),
    ),
    Task(
        "aliases",
        """A(pairs) resolves directed aliases from [name,target] string pairs. Last pair
wins. Return a Map in first-key insertion order, from each declared name to its final
target. Any name whose path reaches a cycle maps to null. B(map,names) groups input
names by final target from that Map, using the name itself for unknown names. Skip
null targets. Return an array of [target,arrayOfNames] groups preserving first-seen
order of targets and names and retaining duplicates.""",
        """pairs=>{
  const m=new Map(pairs), out=new Map();
  for(const key of m.keys()){
    const seen=new Set();let x=key;
    while(m.has(x)){
      if(seen.has(x)){ x=null;break; }
      seen.add(x);x=m.get(x);
    }
    out.set(key,x);
  }
  return out;
}""",
        """(m,names)=>{
  const groups=new Map();
  for(const n of names){
    const key=m.has(n)?m.get(n):n;
    if(key===null)continue;
    if(!groups.has(key))groups.set(key,[]);
    groups.get(key).push(n);
  }
  return [...groups];
}""",
        (
            "eq([...A([['a','b'],['b','c']])],[['a','c'],['b','c']])",
            "eq(B(new Map([['a','c']]),['c','a']),[['c',['c','a']]])",
            "eq(B(A([['x','x']]),['x','y']),[['y',['y']]])",
        ),
        (
            "eq([...A([['d','a'],['a','b'],['b','a']])],[['d',null],['a',null],['b',null]])",
            "eq([...A([['a','b'],['b','c'],['a','x']])],[['a','x'],['b','c']])",
            "eq(B(A([['__proto__','']]),['__proto__','']),[['',['__proto__','']]])",
            "eq(B(new Map([['n',null]]),['n','n']),[])",
            "eq(B(A([]),['2','1','2']),[['2',['2','2']],['1',['1']]])",
            "eq(B(A([['a','b'],['b','c']]),['c','b','a']),[['c',['c','b','a']]])",
        ),
    ),
    Task(
        "rollover",
        """A(rows,period) unwraps a circular counter from readings [time,value]. Sort by
time, using only the last input row for duplicate times. Return ordered [time,absolute]
pairs starting at the first value. Each decrease means one wrap by period, a positive
integer. B(points,from,to) uses this result to compute the increase between two ordered
times using linear interpolation, clamping outside to the nearest endpoint. Return
zero for fewer than two points. Do not mutate any input.""",
        """(xs,p)=>{
  const out=[];let last=0,offset=0;
  for(const [t,x] of [...new Map(xs)].sort((a,b)=>a[0]-b[0])){
    if(x<last)offset+=p;
    out.push([t,x+offset]);last=x;
  }
  return out;
}""",
        """(xs,a,b)=>{
  if(xs.length<2)return 0;
  const get=t=>{
    let i=xs.findIndex(x=>x[0]>=t);
    if(i===-1)return xs.at(-1)[1];
    if(i===0)return xs[0][1];
    const [x,y]=xs[i-1],[u,v]=xs[i];
    return y+(t-x)*(v-y)/(u-x);
  };
  return get(b)-get(a);
}""",
        (
            "eq(A([[2,1],[1,8]],10),[[1,8],[2,11]])",
            "eq(B([[0,2],[4,10]],1,3),4)",
            "eq(B(A([[0,9],[4,3]],10),1,4),3)",
        ),
        (
            "eq(A([[0,8],[2,1],[4,0],[2,3]],10),[[0,8],[2,13],[4,20]])",
            "eq(A([[4,0],[1,2],[4,2]],3),[[1,2],[4,2]])",
            "eq(B([],0,1),0)",
            "eq(B([[1,7]],-1,10),0)",
            "eq(B([[1,1],[3,5],[5,6]],-3,7),5)",
            "eq(B(A(Object.freeze([[4,9],[1,8],[5,0]]),10),4,9),1)",
        ),
    ),
    Task(
        "runs",
        """A(text) run-length encodes a string by Unicode code point as [symbol,count]
pairs. Never normalize. B(runs,start,end) returns the half-open slice of decoded text
in code-point coordinates. Use Python-style clipping with negative indices from the end.
Both integer indices are supplied. Counts may reach one billion. Only materialize the
requested output, never the full decoded input to obtain a small slice.""",
        """s=>{
  const out=[];
  for(const c of s){
    const p=out.at(-1);
    if(p && p[0]===c)p[1]++;
    else out.push([c,1]);
  }
  return out;
}""",
        """(xs,i,j)=>{
  const n=xs.reduce((a,x)=>a+x[1],0);
  const clip=x=>x<0?Math.max(0,n+x):Math.min(n,x);
  i=clip(i);j=clip(j);
  let k=0,s='';
  for(const [c,l] of xs){
    const cnt=Math.min(k+l,j)-Math.max(k,i);
    if(cnt>0)s+=c.repeat(cnt);
    k+=l;
  }
  return s;
}""",
        (
            "eq(A('aaab'),[['a',3],['b',1]])",
            "eq(B([['a',3],['b',2]],1,4),'aab')",
            "eq(B(A('aabb'),0,2),'aa')",
        ),
        (
            "eq(A('🎉🎉!'),[['🎉',2],['!',1]])",
            "eq(B(A('🎉é🎉ab'),-4,-1),'é🎉a')",
            "eq(B([['x',1000000000],['🎉',3]],-4,-1),'x🎉🎉')",
            "eq(B(A('abc'),-5,5),'abc')",
            "eq(B([],1,2),'')",
            "eq(B(A('ab'),3,-2),'')",
        ),
    ),
]
