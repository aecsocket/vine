# Links

- https://www.youtube.com/watch?v=d3nuepnbmC4
  - REALLY good explanatory video, made a lot of sense to me
- https://pages.hmc.edu/harris/ddca/ddca2e.html
- https://pages.hmc.edu/harris/ddca/ddcarv.html
- https://hdlbits.01xz.net/wiki/Main_Page
- https://nandland.com/lesson-1-what-is-an-fpga/
- https://blog.rhye.org/post/fpgas-for-software-engineers-0-basics/
  - https://x.com/ludwigABAP/status/1873080552821297222
- https://fpgacpu.ca/fpga/outline.html

## nandland

starting with this.

https://nandland.com/lesson-7-what-every-software-programmer-needs-to-understand-about-hardware-design/

state machines - I get it. it's like rust futures, or coroutines more generally.

learning about FIFO queues https://nandland.com/lesson-8-what-is-a-fifo/ - I get this. it's basically just rust MPSCs. and you can't write to a full queue.. yeah they're isomorphic! depth of a FIFO = channel capacity. width of a FIFO = the datatype `T` of the `mpsc::Sender/Receiver<T>`. except in FPGA the data is always binary, wires, so the depth is expressed in bits.

this has me thinking, how could you use them? crossing clock domains.. perhaps for parallelism between cores executing the IVM reducdtion?

> FIFOs are one of the basic building blocks for FPGA designers and are critically important to understand and use correctly!

well yea like rust concurrency lol

metastability: this reads like data races in computers. it seems so analogous.

ok done reading, it seems simple enough but I need some hands on practice.

## HDLBits

got partway thru. I get the basic idea of writing verilog. want some proper practice tho.

# Building

## 21 Oct

got a basic BRAM working. want to get interactions running now. I think the simplest way is to make an interact.sv, have it take 2 words, and the system memory, then work with that. somehow? idk.

ok got heap memory, and memory allocator working. fairly simple bump alloc + free list nothing too hard. now port linking is a pain in the ass and complicated.

I just had a thought. for any real applications, you will need at some point to store big ass blobs in memory. now, vine doesnt represent that very well. you can have lists (head + tail), or arrays, but these all have a not-insignificant amount of memory overhead. could we do better? what if, at the hardware (or IVM) level, you have an extrinsic to freeze a byte array. this is stored and is immutable at the hardware/machine level. and you get back a handle to that data. and you can do random indexing into that data. like a byte array. so its like an `Arc<[u8]>` essentially, but at the hardware level. and its interesting, because it kinda fits nicely with the memory management story of vine/ivy! your nodes are all auto-garbage collected, cause of the nature of the language, but some stuff you DO want to share, like binary blobs or pngs or whatever. that gets ref-count garbage collected. when the last handle is erased in the net, then the hardware will actually free up all that memory. that kinda fucks up the freelist idea tho, imagine freeing a 2GB file and you have to do 2 billion free operations on the free list... fuuck that would suck. hmmmmm. much to think about!

## 22 Oct

apparently that idea I had last night, they already thought about shared immutable state in a vine PR. good that I came up with something similar independently I guess!

I decided I didn't like verilog, and I knew about Amaranth I saw a guy on youtube using it, so I was like what the hell let's try it. I gotta say it's a lot more readable, and it takes care of a lot more of the edge cases/reset/clock/etc. stuff, so I'm sticking with this. its very nice.

I got the heap/alloc/link (partially) reimplemented in Amaranth, but I'm worried about testing. I know I have testbenches but thats lowk not enough. I started to look into formal verification instead, I think I can get AI to autogenerate a bunch of formal verification test cases for my alloc module.

I GOT THE LINKER WORKING! I had no clue what the old code was doing, so I sat down, made a new file, and decided to oneshot the new impl myself. And it worked almost perfectly on the first try! I just forgot to check if wire A == wire B.

Now for the worklist.. I think I need a stack for this. How do we handle worklist stack overflows? Shit... uh idk. We need maybe "CPU registers" or fault registers so if we overflow we stop all computation? And hard reset? Idk really.

This gets me thinking... CPUs have faults and fault handlers. So you can go: get a segmentation fault, and it goes into the interrupt descriptor table (IDT), finds the kernel's IDT entry for a segfault, and runs that code. if *that* interrupt segfaults, then it triple faults and the system hard resets. Could we have interrupt handlers in our interaction net hardware? is that a good idea? Maybe if you store a port/net in a table? I don't really know... Could use it for worklist overflow and for out of memory?

the grafting scares me. external IO scares me.

## 23 Oct

got my arty a7 artix-7 100T today, been trying to program it. seems simple enough, had to install vivado which eh whatever.

implemented alloc/free statistics hardware registers, want to add them for more stuff like erases/combs/grafts/etc. and output them to a host so I can see more detailed info.
one thing thats really interesting is how like, I actually understand what a CPU register is physically now. its actually a piece of hardware on the CPU which electrically adds when like the timestamp counter increments or an instruction is performed. i know thats obvious thats literally comp sci 101 but its like, oh *that's* how it works in silicon.

hmm for the other hardware counters, like the number of erases, we have a little issue. we increment it in 2 places: the link module and the interact module. (tbf maybe they should just be the same module? im not sure tbh. i think maybe yeah. idk.)
anyways assuming we keep it split, then the link needs to add a count, and the interact needs to add an erase count. we can do this by either:
- arbitrating a request between the 2 to increment count
  - thats lowk dumb we dont want to stop the fsm because of waiting for a counter req
- storing TWO counters, one for the interact and one for the linker, then the final `stat_erase` is combinatorially eq to `link.stat_erase + interact.stat_erase`

i think the 2nd approach makes more sense, but we have to dedicate another 64 bits for the counter. (or acc we can use smaller registers)

WAIT i actually might be completely wrong. linking only erases, interactions may annihilate. just read the IVM source, yes that looks right. ok so we dont have to worry about this yippee. I confused erasure for annihilation

## 28 Oct

Working on the rest of the interactions in the interactor. do we *really* have to wait 2 times for the linker? what if we had 2 linker units for erase/copy? or 4 for commutation? I know we still have competition on the heap/alloc arbiter, but..? Something to experiment with. Might speed up the interact engine to do things in less cycles.

what about vectorized/wide allocations?

ok one thing that REALLY annoys me about this design is the fact that we can only do one memory read/write at a time, and only one-word alloc/frees at a time. this seems lowkey ridiculous and this has gotta be something I can speed up.
the bump allocator + freelist architecture _really_ has gotta be improved bro. Our fundamental limitation is 1 read + 1 write per clock cycle; but maybe allocating in pages of 2 words? or pages of 4 words? but that is probably TERRIBLE for fragmentation.
also how are we eventually gonna handle frozen immutable shared memory like that vine proposal I talked about on 21st? cause I'm sure as hell not doing 2 billion pointer chases to allocate 2gb of memory from our free list. and its unreasonable to use 2 separate heaps, one for the net and one for immutable shared data. (or is it? my gut tells me this is a really bad idea cause RAM is already scarce enough.)

Anyway that's thinking for another time, but rn I need to make the allocator vector-aware anyway, because implementing commutation without vectorized alloc is dumb. You're telling me I need FOUR FSM states to represent the allocations a commutation does? That's dumb the allocator should just be vector aware instead, even if behind the scenes its still N allocs = N cycles.

Going back to an earlier design decision rn. The interactor is wired to a link unit externally, because I assumed that smth else needs to use the linker. But now looking at it more, the interactor really needs more than 1 link unit, otherwise it has to go through 8 (!) FSM states to do a commutation. That's also not great... what if I just gave the interactor 8 link units? We can't speed up memory access obviously but we CAN do all links as one big batch which we await much easier. If we do that, then where else is linking used? Looking at the IVM:
- in the interactor (duh)
- in grafting (could reuse the interactor's?)
- in the IVM runtime setup - linking the IO port up

This is a very small inventory of callsites... we can give the interactor its own 8 linker submodules, then we instantiate 1 extra linker for runtime setup that remains mostly unused. Then the interactor has to arbitrate memory access tho. That's.. less than ideal but we would need to arbitrate memory access anyway. And of course we can play around with this later - if we need to reduce silicon space/LUT usage, we can give an interact unit 4 linker units + split commutation into 2 FSM states. Or 2 LUs + 4 states.

Ok I think I managed to implement arbiters in a very clean and simple way. We have a generic `Arbiter` which just does the round-robin prio logic, takes in a `request` and outputs a `grant` bitfield. Then we have `AllocArbiter`, `HeapArbiter` etc. which just use that and when a client wins a request, we `wiring.connect` the two up. The `*Arbiter` classes are all almost exactly the same, apart from what constitutes a "client wants a request" signal, which is pretty cool. I'm no expert but I think this is a clean implementation.

nevermind my arbiter transactional model is wrong FUUCKKKK

## 29 Oct

GPT linked me this https://fpgacpu.ca/fpga/outline.html - looks useful.

Okay, it's getting kinda impossible to write more Amaranth code without addressing something important. *Everywhere* in this code I'm writing like, request alloc -> in the next FSM state, hold alloc high + wait for grant -> in the next FSM state, hold low and wait for done. Repeatedly. And this is happening with alloc, with heap, with stack, everything. it's REALLY hard to follow the actual goddamn control flow. I need to spend some time designing some kind of way to generate this code at a higher level, otherwise I'm gonna go insane.

## 31 Oct

I've still been grinding away at amflow. I got amflow working with control flow and stuff as well, mostly AI coded but I did the design, because I cba to figure out the details of how Amaranth and Python work. I'm here to learn hardware.

Anyways, I got the heap, allocator, stack, linker, interactor all rewritten with the new amflow API and it's SO much more readable!! You can actually track control flow with `yield`s and `f.If` and `f.While` etc, it's amazing.

To implement commutation, I have to implement something new in the allocator. 2-word allocations and frees. Otherwise, I can't guarantee that `word ^ 1` points to a port; the free list stores individual freed *words*, not *word pairs*, so `word` might be a valid allocation I get from the allocator, but `word ^ 1` not necessarily. I want to match the IVM here, which allocates in pairs of words, and frees in individual words, but only finishes the free once BOTH words (both *halves* of a *pair*) are freed.

My AI raised something interesting. The IVM uses the heap to track allocator bookkeeping - when a word is freed, we write `!0b111 = 0b1111_1111_[...]_1000` into it - this is a `Tag.INVALID` with all-ones payload and label. AI proposed that we have a `list[pending]` bitfield, which takes `capacity_in_words / 2` bits of extra FPGA memory. That is, if I have a heap of 1KiB/1024 words (64KiB of memory), I need 0.5KiB (512B) of extra DRAM to track which pairs are freed. For a heap of 256MiB, that's 512KiB of memory used for allocator accounting. This lets us avoid a heap write, but I *really* don't like that extra memory usage. I think we have to go with the heap write here; we can't waste this memory, and also we'll eventually have to touch the heap anyway.

Also in theory I can make the allocator work on "pages" instead of "pairs" (or rather, a pair is just the case where page size = 2 words), but theres not much point. But just interesting to note.

type safety thought: rn our heap works on `Word`s, and it can't work on `Port`s directly because the heap writes arbitrary words in, when it writes addresses for the free list. this means that reading a value from the heap isn't guaranteed to be a Port. but it would be nice if it did? cause then you dont have to cast between words and ports.

now the thing is, a Word is 64 bits, and the allocator writes 45-bit Addrs in. a Word can *store* an Addr - Wires store Addrs in their `payload`! so what if, instead of the Alloc writing Addrs into the heap, they wrote `Port(tag: Tag.NONE, payload: <addr payload>, label: 0)`?

actually I just implemented the above ^^ was pretty easy.

## 1 Nov

I'm working on a big scary part now - GRAFTING. Why is grafting so complicated here? Up until this point we've been working under the assumption that all initial ports were specified in memory/heap somewhere. With grafts that calculus changes, and now a `Port(Tag.GRAFT, payload: 0x1234, label: 0)` points to a _graft struct_ at index `0x1234`. That graft struct is NOT a `Port` or a `Word` - it's a `Graft`, which I assume would look like:
- `heap[base][30:0] = next_register: Register`
- `heap[base][31:31] = error: bool`
- `heap[base][64:32] = instructions_len: u32`

That mirrors the Rust `struct Graft`. So actually, wait... a whole `Graft` could fit in a single 64-bit word. Use the lower 31 bits for `next_register`, the 32nd bit for `error`, and the upper 32 bits for `instructions_len`; then the instructions data is stored contiguously after `heap[base]`. This assumes that we ALWAYS have a variable-sized contiguous allocation after `heap[base]` - we can assume this on program startup, yes, but _not necessarily_ if/when we load an arbitrary program.

This is an important point to note too. I'm planning for the hardware to be able to load arbitrary programs - so from an existing FlatNet it can put arbitrary programs into its heap, which means arbitrary Grafts. Which means we _will_ need to de/allocate grafts in the heap.

This brings me onto what I just thought about... the free list. That currently uses a separate bit of DRAM to store its stack, but really it shouldn't be, it should use our available global memory. Or should it? I mean, I don't know how big an active list might get, and in theory it could be huge, so we should allow tucking it all away in DRAM if we need to.

Back to grafts... that whole thing about contiguous allocation. Once we introduce the idea of de/allocating programs and grafts, we like don't have a guarantee of that at all. Which means we probably need an MMU... and a TLB... ok this is getting scary. WAIT maybe we don't need to! The graft can be a chain of allocations, and we don't need contiguous memory, just store the address of the next allocation at the end. OK crisis averted no need for an MMU (yet).

Annoyingly this means I have to go back on the thing I did yesterday where `Heap` works on `Port`s not `Word`s.

## 2 Nov

I actually got the whole engine working on a real board - I got AI to make the UART statistics output thing because I literally cba at that point, but it's UART it's not like it's particularly complicated so I can recreate it myself if need be. not like there aren't resources on implementing UART tx/rx on an FPGA online.

Ok this is kinda ridiculous, my design was sitting at -18ns WNS which is TERRIBLE, and it was like 2am so I just kept prompting to get it down to 0.076ns WNS. It looks like a `yield` bomb went off in my codebase, but basically my AI added yields everywhere to add clock cycles; flattened the arbiters to avoid some combs there; and added an output register to heap memory, adding an extra clock cycle between req and resp BUT improving slack. I need to go over all of the changes and unfuck it but hey at least it works now, and I know that it *can* work on a real board.

anyway, now the hard part is extending this. Adding a DRAM controller so I can talk to the 256MiB of onboard DDR3 RAM, pipelining the memory ops and interact ops to improve throughput. I *thiiink* that we know the latency upper bound of all ops on our board (like allocs, links, interacts), so we should be able to design perfect pipelining, I think? perfect pipelining as in under perfect conditions there arent any bubbles in the pipeline. I have to think about it a bit more, but I get the general idea of how to make this work.

Also while talking about the memory design I realised something - our Heap is 1 memory port which is like the least throughput you can get, but we *can* synthesize multiple memory banks, each with their own rw ports. That would improve our throughput massively if we can use it properly, and reduce num of cycles needed for a lot of stuff. In particular, the pair alloc -> it always allocs 2 words from the memory block, so why dont we give it 2 memory blocks/2 read ports, so it can do them in parallel? We have one block/bank for odd allocs, and one block/bank for even. Mux the read port based on the LSB - 0 = even alloc bank, 1 = odd alloc bank. Helps with pair alloc; idk about page alloc. Oh that reminds me we also have to move the worklist stack into the heap. we have the page allocator now so should be a lot easier.

So, also if we talk to onboard DRAM then like, we WILL need to handle caching. Thankfully we don't need MESI cache coherence bullshit (thats like one of the whole reasons this arch is good), but we still need to say like, oh we're accessing an address that's not in our cache line, we need to fetch some stuff into memory. Not a cache line necessarily though - we can't exploit memory locality, since there's no guarantee that the next ops will be nearby in RAM. Instead, we can exploit the *worklist!!!!* We have a literal list of "what work are we gonna be doing next" - that is essentially our list of "what addresses need to be in cache soon?" So we can implement a hardware prefetcher which isn't heuristicslop! I don't have the exact cache design in my head rn, but I think I can figure this out. This is totally doable.

Also when I start reimpl'ing stuff, then I will need to take WNS into account a lot more. Cause obviously this caused problems for me lol.

One thing I really need to start thinking about: how will the program load another program which it hasn't been programmed with?

## 7 Nov

Investigating shared mutable state in Vine. I wrote a dummy http server `http.vi` which has a `num_visits: N32` as shared global state among all route handlers. It accepts a tcp stream, makes an `io.split() = io2`, uses that `io2` for the task, and pushes `io2` onto a list. after the `while io.forever()` we merge all the `io2`s into the original `io` - this is essentially fork/join model. Now, the interesting part is that `num_visits` - each `handle_stream(io2, &num_visits`) gets a ref to that. But that's BAD - it means that every stream handle task is serialized on `num_visits`. even tho we split the IO, we still need to finish `handle_stream` to know what the new value of `num_visits` will be. So we've unintentionally serialized all our tasks.

My initial solution was to make a `Mutex` extrinsic which makes a critical section by blocking the thread - its literally just a wrapper around a rust mutex nothing fancy. But, obviously this blocks the worker, which is bad. Instead I was pointed to the `atomic` branch which uses a new type called `#root::Atomic`. Here's how it works:

```rs
// make a new atomic counter
let counter = Atomic::new[N32](0);

// use the counter
counter.access((), fn((), &count: &N32) {
  count += 1;
});
```

Explanation of the syntax:
- `.access((), ..)` - the `()` is what this access *depends on*.

  So, in order to access `counter`, we must first wait for `()` to be available to the IVM - that is, we *await* `()`. However, `()` is trivially awaitable - it's always ready. So this is essentially: for any `t: Atomic[T]`, `t.access((), f)` is equivalent to `f(the value under t)`.

- `.access(.., fn((), ..))` the `()` in the `fn` sig is the same context type passed in as the first argument to `access`.

  So this is basically saying, "once you're inside this `fn` body, *both* the context you wanted and the atomic counter are available*.

This kinda sounds like a coroutine, but I think that's the wrong mental model here. Since the IVM doesn't really have the concept of tasks or awaiting.

In the internal machinery, await looks like this:

```rs
pub trait[T] Await {
  fn _await[F; fn F(T)](value: T, f: F);
}

pub impl tuple_nil: Await[()] {
  fn _await[F; fn F(())]((), f: F) {
    f(())
  }
}

pub impl n32: Await[N32] {
  fn _await[F; fn F(N32)](value: N32, f: F) {
    if value == 0 {
      f(value)
    } else {
      f(value)
    }
  }
}
```

Basically the way to read this: `Await` lets you say, "if `Await[T]` (basically rust `T: Await`), wait for `t: T` to resolve to a real, actual value in the machine, then run `f(t)`".

Now, from a sequential programming model, this kinda doesn't make sense. If you call a function `some_val.do_await(|the_same_val| {})`, then, like... you already *have* `some_val` to call `do_await` on it! Why the hell would you need to access it in a closure? You literally *have it in your CPU register* (or your stack or wherever). In the IVM, this isn't the case! Saying `let x = some_val.do_some_fn()` just says, "connect the place `x` to the result of `some_val.do_some_fn()` - but I have no clue when that'll happen". But because we're more describing a *graph of dependencies* here, then it's not guaranteed that `some_val` is actually available at this point in the code flow.

For example, take this code:
```rs
fn foo() {
  let x = 6 + 7;
  let y = do_a_computation();
}
```

In a traditional CPU, this would emit assembly like:
```asm
mov r1, 6
mov r2, 7
add r3, r1, r2 ; register r3 is used for x

jmp do_a_computation
mov r4, ret_val ; register r4 is used for y
```

Written like this, this implies a sequential dependency between r3 and r4, because assembly and machine code represents a step-by-step series of instructions to do. Obviously there isn't a dependency between r3 and r4 here though; and modern CPUs know this. That's why they do out-of-order execution and try to figure out on the fly whether r3 and r4 depend on each other, and if not they can reorder these if it makes more sense for performance.

However, the compiler *already knows this data dependency!* We shouldn't have to force the CPU to do heuristics to figure this out; we already *knew this when we wrote the damn machine code!* So Vine would see the above code, and build a net that instead looks like:
- wire `x` is the result of `vi:n32:add(ivm:n32#6 ivm:n32#7)`
- wire `y` is the result of `ivm:graft[:do_a_computation]`

Note that this is explicitly **not** a list of instructions to do step-by-step. It just tells the computer, "if you ever want to figure out what `x` is, then do `vi:n32:add(..)`"; NOT "add 6 and 7, then put it into x". It's always possible that we just never use `x`:

```rs
fn foo() {
  let x = 6 + 7;
}
```

`foo` doesn't output anything, it's entirely pure, so the whole `6 + 7` computation is wasted, so the computer will never even ask what `x` resolves to; nothing ever wants to know what `x` is.

Anyway, how does this relate to `Await`? Imagine we have this code:
```rs
let counter: N32 = 0;

let do_an_expensive_calc = fn(&io: &IO) { io.sleep(1000); 1337 };
let expensive_value: N32 = do_an_expensive_calc(&io);

counter += expensive_value;
```

We want to add `expensive_value` (which we only know after a really complex computation) to `count`, and the code above perfectly encodes the dependency chain here:

- the final value of `counter`
  - ..depends on the current value of `counter` and `expensive_value`
  - ..`counter` is already 0 as we know
  - ..`expensive_value` depends on `io.sleep(1000)` finishing

Everything is cool and awesome.

Now take this code:
```rs
fn main(&io: &IO) {
  let tcp_listener = open_http_server(&io);
  while io.forever() {
    let tcp_stream = tcp_listener.accept(&io);
    let io2 = io.split();
    handle_http_request(&io2, tcp_stream);
  }
}

fn handle_http_request(&io: &IO, tcp_stream: &TcpStream) {
  let some_value = do_db_ops(&io);
  tcp_stream.write_html("<h1>val = {some_value}</h1>");
}

fn do_db_ops(&io: &IO) -> N32 {
  io.sleep(1000);
  1337
}
```

Here, our goal is to listen for incoming HTTP requests, then do some expensive processing based on that request (1 second!), then return the result to the caller. As written, this code works perfectly - because notice the dependency chain:
- `tcp_stream` depends on `tcp_listener.accept(&io)`, which depends on `&io`
- where do we get `io` from?
  - on the first iteration, it comes from the `io` handle that we got given in `main`
  - on subsequent iterations, it comes from doing the `io.split()` call - remember that `io2 = io.split()` desugars to `(io, io2) = split(io)`, so we need `io.split()` to finish before we get the `io` for the next `io.forever()` iteration
- `handle_http_request` only depends on `io2`, which is fully independent of `io` after the `io.split()` call
  - therefore, **we don't have to wait for `handle_http_request` to finish, to process the next `io.forever()` iteration!**

This is INCREDIBLY POWERFUL!!! In Rust, you'd have to do `std::thread::spawn(|| handle_http_request(..))` or `tokio::spawn(|handle_http_request(..))` - in Vine this is **entirely unnecessary** due to how dependencies, concurrency, and parallelism works. You just *say what you want to happen*, rather than *how you want the OS/task runtime to do it* (`tokio::spawn` etc.)

BUT - there is a problem with this approach. Consider this:
```rs
fn main(&io: &IO) {
  let num_visits: N32 = 0; // <-- new!
  
  let tcp_listener = open_http_server(&io);
  while io.forever() {
    let tcp_stream = tcp_listener.accept(&io);
    let io2 = io.split();
    handle_http_request(&io2, &num_visits, tcp_stream);
  }
}

fn handle_http_request(&io: &IO, &num_visits: &N32 tcp_stream: &TcpStream) {
  let some_value = do_db_ops(&io);
  num_visits += 1; // <-- new!
  tcp_stream.write_html("<h1>val = {some_value}, you are visitor number {num_visits}</h1>");
}

fn do_db_ops(&io: &IO) -> N32 {
  io.sleep(1000);
  1337
}
```

We've added a `num_visits` - each HTTP request will do expensive database ops, then increment the visits counter (or in the opposite order; doesn't matter for this example). Now notice what happens with our dependency chain:
- we need `io` for the `io2 = io.split()`, and for the `handle_http_request(io2, ..)`
  - on the first iter, we get it from `main(&io)`
  - on subsequent iters, we get it from the `io` left over after `io.split()`
  - everything is OK like before
- we *also* need the latest value of `num_visits`; where do we get that from?
  - on the first iter, it comes from `let num_visits: N32 = 0` - no problems here
  - on subsequent iters, we **have to wait** until `handle_http_request` is done with the `num_visits` counter - this means we **have to wait** for `do_db_ops`
  - this means that, to start the next `io.forever()` iteration, we have to have `num_visits` available, which is **only available after the last `handle_http_request` is done**

We have accidentally serialized our whole HTTP server!

Well, shit. What do we do?

`Atomic[T]` of course!

```rs
fn main(&io: &IO) {
  let num_visits = Atomic::new[&N32](&0); // <-- new!
  
  let tcp_listener = open_http_server(&io);
  while io.forever() {
    let tcp_stream = tcp_listener.accept(&io);
    let io2 = io.split();
    handle_http_request(&io2, num_visits.fork(), tcp_stream);
  }
}

fn handle_http_request(&io: &IO, num_visits: Atomic[N32], tcp_stream: &TcpStream) {
  let some_value = do_db_ops(&io);

  // new!
  let num_visits_now = num_visits.access((), fn((), &num: &N32) {
    num += 1;
    num_visits_now
  });
  
  tcp_stream.write_html("<h1>val = {some_value}, you are visitor number {num_visits_now}</h1>");
}

fn do_db_ops(&io: &IO) -> N32 {
  io.sleep(1000);
  1337
}
```

Now our dependency chain has changed:
- to do the next iteration of `io.forever()`, we require `io` and `num_visits` to be available
  - `io` is fine, as discussed before
  - `num_visits` is never consumed or referenced by `handle_http_request` - instead, we make a *copy* of `num_visits` (`num_visits.fork()`), and pass that copy into the function
  - this leaves the original `num_visits` immediately accessible for the next iteration

So we've solved the "don't accidentally serialize requests" part. What about actually using the counter? How do you get the `N32` out of an `Atomic[N32]`?

That's where `Atomic[T]::access` comes in - you give it 2 things:
- a context `C`, in our case `()`
- a function `fn(C, T)` to run **once the context and atomic value are available**

The semantics of this operation is: once the context and the value are ready to use, *then* we run the `fn()` which increments `num += 1`, and gives us back the new `num_visits_now`. So it gives us a way to sorta "join" on two values being available, then do an op on it.

Anything inside the function is effectively the critical section of this atomic - no other work can be done on this `num_visits` atomic while the function is being reduced to normal form. Once the `num_visits_now` (the final value) has been computed, the underlying atomic value is now available again, and the condition ("both the context and value are available") is satisfied for the next caller.

Why the context? Well, our `access` might require something from the environment:

```rs
let how_much_we_increment_num_visits_by = do_db_ops(&io);

// new!
let num_visits_now = num_visits.access(
  how_much_we_increment_num_visits_by,
  fn(hmwinvb, &num: &N32) {
    num += hmwinvb;
    num_visits_now
  }
);
```

This gives us a way to explicitly say, "wait for the db op to finish, *then* enter the critical section".

So we don't even need any mutexes or blocking to express this - all of this can be done with regular IVM constructions like ports and wires! How? I still don't fully understand this part, but the basic idea is that we add the critical section work to the worklist *only once its deps are satisfied*; and to satisfy the 2nd dep (the "value is available" dep), that can only be done *once the previous caller has exited the critical section*, and has returned the `value` to its original place.

I forgot to mention how this ties into the `if value == 0 { f() } else { f() }` stuff. That is admittedly really weird code, but there's a simple reason for it:
- `value` is an extrinsic value (it's a `vi:n32`).
- There isn't a way to inspect an extrinsic value, apart from through extrinsic calls (like `vi:n32:eq`, which is what `value == 0` desguars to).
- We want to only evaluate `f()` once `value` is ready - the `Atomic` internally does `context.await(..)`, so `value` is the `context` here.
- Therefore, to establish this "wait-until" relationship, we must depend on *inspection* of the extrinsic value, which would require the IVM to resolve it to a real value.
- In the case of `vi:n32`, we do this via a `vi:n32:eq` call.

---

I've been working on changing the atomics API from:
```rs
let x = Atomic::new(0);
let y = x.access(some_calc, fn(some_calc, &x: &N32) {
  x += some_calc;
  x
});
io.println("{y}");
```

to
```rs
let x = Atomic::new(0);
let y = do {
  let x = x.access(&some_calc);
  x += some_calc;
  x
};
io.println("{y}");
```

which I believe is a more ergonomic solution. I've figured out how to solve it, and it's like stupidly simple lol.

First I played around with changing the `Await` machinery from:
```rs
pub trait[T] Await {
  fn _await[F; fn F(T)](value: T, f: F);
}
```

to
```rs
pub trait[T] Await {
  fn await(value: T) -> T;
}
```

This still lets us do things like:
```rs
pub impl n32: Await[N32] {
  fn await(value: N32) -> N32 {
    if value == 0 {
      value
    } else {
      value
    }
  }
}
```

So we can express the "depends-on-observing-the-value" relationship here, but this *doesn't* let us combine this dependency with something else to express a "depends-on-two-things":

```rs
pub fn .access[T, C; Await[C]](&Atomic[T](&token), &ctx: &C) -> &T {
  // awesome, we can await on `ctx`!
  ctx = ctx.await();
  // ..but this access doesn't depend on `ctx` at all. :(
  // and we can't make it do so. :(
  token.access()
}
```

So instead, I reverted the `Await` machinery to how it already is, and instead looked at changing `.access`. The solution turned out to be stupidly simple.

We went from the following:
```rs
pub fn .access[T, C, F, R; Await[C], fn F(C, &T) -> R](&Atomic[T](&token), ctx: C, f: F) -> R {
  let output;
  ctx.await(fn (ctx) { output = f(ctx, token.access()); })
  output
}
```

to:
```rs
pub fn .access[T, C; Await[C]](&Atomic[T](&token), &ctx: &C) -> &T {
  let output;
  let new_ctx;
  ctx.await(fn (ctx) {
    output = token.access();
    new_ctx = ctx;
  });
  ctx = new_ctx;
  output
}
```

When we enter the `await` closure, we can just assign the `&T` we get to a variable *outside of that closure*, and then *return that assigned value*. That way, the caller can get the real `&T` out; the "depends-on-two-things" relationship is preserved; and the critical section is preserved, since the critical section only ends once the final value is put back into `output: &T`.

My HTTP example seems to work the same with both the original API and my version of the API.

---

Back to looking at hardware. Gotta be honest, I hate the state of HDLs right now. My initial prototype was SystemVerilog which was *okay* but has a bit too much footgun-y for my liking, and is just kinda clunky to use compared to modern langs and toolchains. Amaranth was *way* better to develop in, and I do like it a lot, but the lack of type safety and LSP support/type annotations makes it also not great to develop in. Also the `wiring.Signature` stuff doesn't sit super well with me, I feel like there's a better approach. I tried to implement my design in Spade today, and I can definitely see the appeal of it with its toolchain, build system and language. But honestly speaking, I found actually writing the logic *way* worse than even SV. There's no way to do a construct like:

```
some_signal <= init_value;
if some_other_signal:
  some_signal <= the_second_value;
```

And this "control flow but not really control flow" stuff gets *really* deep in the designs I'm writing - even the simple stuff like the page allocator, which is relatively simple. I like a lot of its other features - the typing, the `fn` and `map`s and stuff, it's good - but it's just genuinely impossible to write actual logic in it. At least the pipelining seems well thought-out.

I have no clue what to do with HDLs here. Honestly I would get the most velocity from just Amaranth or SV directly. I have a little prototype `shitty-hdl` in the works, but I'm not sure if that will go anywhere, and I feel like I'll end up writing the wrong design.

Anyways, away from HDLs and to the actual hardware. I had a thought about the page allocator: on any given clock cycle, there are 4 possible input states to it:
1. no alloc request, no free request
2. alloc request, no free request
  - in this case, we prefer popping the free list, and bump allocate if empty, and signal OOM if, well, OOM
3. no alloc request, free request
  - set `free_head <= page`, and write the current `free_head` into `heap[page]`
4. alloc request, free request
  - we can just give the guy who requested alloc, the page of the guy who requested free, **and do zero real work!**

So the cases 2, 3 require us to potentially stall on a DDR RAM read (maybe 10s? 100s? of cycles). Case 4 is just a nice optimization that I thought of. Also, we can fulfil the requests in case 4 even if we're still stalled on a memory read - case 4 requires no heap access, which is cool. So what we could do is have like: if we're stalled on a memory read, and a client wants to allocate, then we block that client; then if another client wants to come in and free, we can immediately unblock those two and free up the alloc and free client slots. This is like, a super micro optimization, but still good in theory I guess?

I believe we can also apply the same trick to the pair allocator.

Also, the page allocator works on pages of like, idk, 256 words. If we allocate a page from the free list, then we (might) have to call out to DDR RAM to fetch the next item in the free list we just popped off. But what if we cached parts of the free list in onboard BRAM? Like, there's only one page allocator on the whole design, so all the page-related reads/writes go through us anyway. What if we had like:
- client wants to allocate a page
- our free head says `0x6700` is the next base addr free (assume the low `0x00` is the offset in the page)
- our cache says that `heap[0x6700] = 0x6900`, and `heap[0x6900] = 0x4200`
- so we know that our free list is `0x6700 -> 0x6900 -> 0x4200 -> (free_count - 3 more entries...)`
- this means that we don't even have to do a DRAM read - we can just `free_head = 0x6900` and give `0x6700` to the client
- now obviously, this means that our free list is now `0x6900 -> 0x4200 -> (free_count - 2 more entries...)` - eventually we will run out of cached values
- so whenever we're NOT doing any page allocs or frees, we can take some spare DDR cycles to refill our cache - find where `0x4200` points to (find `heap[0x4200]` from DDR)
- if we try to allocate and we've ALREADY consumed our burst cache of free list entries, then yeah we HAVE to stall. but hey we were faster for a bit!

I believe we can reuse the same design for the pair allocator as well. The page allocator and pair allocator seem very similar I guess?

Ok so that's memory alloc, cool. I guess I'm not *too* worried about implementing this. Also, my FPGA has 256MiB of extra DRAM onboard, limited to a 16-bit bus. So I'm responsible for arbitrating requests for DRAM in my design. IIUC, if I expanded this later to like a DDR3 PHY then the design would be fundamentally the same, but just a different bus size and timing.

So we know how we can cache heap and pair alloc; how can we cache other stuff like the next worklist items? Actually, this is a good time to pause and realise what I've just designed: this isn't a cache architecture where every part of the chip shares a cache, but *different parts of the design have their own caches*. This means that we don't need to arbitrate cache access!

Anyway, back to worklist items. Well, we want to interact `Port(Tag.Graft, 0x12345, 0)` with `Port(Tag.ExtVal, 0d100, vi:n32)`. What states could we be in?
- This is the first worklist item we have, and we have nothing cached; we're forced to stall on a memory access to `0x12345` from DRAM
  - Could we optimize our cache access and like, fetch a cache line? No, this is unnecessary; we have no clue where our next port is gonna point to. And there is *zero* guarantee of memory locality (ok I guess maybe a little bit? But I don't believe a significant amount?), so there'd be no point in trying to fill a cache line, or even having the concept of a cache line.
- Alternatively, we're already midway through running our program; we're already interacting some stuff, and we know that this interaction is *somewhere* in the worklist (maybe item 20 or something), but still a while away.
  - In this case, we literally have the perfect info for a hardware prefetcher to work!
  - Our prefetcher goes through the worklist, sees, "oh this is a `Graft` with payload `0x12345` - that means it will eventually access `heap[0x12345]`", and then it will fetch that data from memory into the interactor cache

So as a worked example:
```rs
worklist: [
  (
    Port(Tag.ExtFn, addr: 0x12000, label: 0),
    Port(Tag.ExtVal, val: 0d100, label: vi:n32),
  ),
  (
    Port(Tag.Comb, addr: 0x67676, label: 0),
    Port(Tag.Erase),
  ),
  (
    Port(Tag.Comb, addr: 0x42000, label: 0),
    Port(Tag.Wire, addr: 0x43000),
  )
]
```

- For the first pair, our prefetcher will try to get `0x12000` if it's not already in cache.
- For the 2nd, it sees that `Comb >-< Erase`, so it actually *doesn't* need to fetch `0x67676`.
- For the 3rd, it'll fetch `0x42000` from memory into cache, but what about `0x43000`? Well, that's a wire, so it should actually try to follow the wire to the end... ig I need to think about this more

Wait, an observation: can we follow the wire `0x43000` before the other worklist items are done? Uh.. maybe? I mean, if `Wire(0x43000) -> heap[0x43000] = Wire(0x44000) -> heap[0x44000] = Wire(0x45000)`, then actually, we can resolve this *without any interaction*, and we can just replace the original cell with `Wire(0x45000)`. Ah but wait we'd need to free the intermediate wires, that's easier said than done. I mean, I guess we *can* do that? Since access to the pair allocator will be arb'd anyway. Yeah, so potentially we have a hardware cache prefetcher PLUS a hardware wire prelinker? Interesting!

And we can also do the above in multiple cycles:
- cycle 1
  - worklist[3]: `(x, Wire(0x43000))`
  - -> `heap[0x43000] = Wire(0x44000)`
  - -> `worklist[3] <- (x, Wire(0x44000))`
  - free word `0x43000`
- cycle 2 (we're still resolving the current active pair, and have made no progress; stalled on ALU?)
  - worklist[3]: `(x, Wire(0x44000))`
  - -> `heap[0x44000] = Wire(0x45000)`
  - -> `worklist[3] <- (x, Wire(0x45000))`
  - free word `0x44000`
- cycle 3 (still stalled...)
  - worklist[3]: `(x, Wire(0x45000))`
  - -> `heap[0x45000] = Port(...)`
  - oh we've reached the end of this wire!
  - -> `worklist[3] <- (x, Port(...))`
  - free word `0x45000`

I also have to think about multicore, but it's already 1:07 AM and I need to sleep.

## 10 Nov

Man I've been busy. Okay, so, HDLs. The state of HDLs, what to do, huh? I'll tell you exactly what to do: _go watch Bryan Cantrill's talks_. I was watching his talk at Jane Street on software and hardware, and [at 1:08:14](https://youtu.be/v0JjG0Qfwi8&t=4094), an audience member asks a question about what Oxide thinks about HDLs. And I suddenly turn to my other monitor, where I was watching it while doing some other work, and go WAIT. HOLY SHIT.

I don't know how I didn't think about this before! Oxide does some _great_ engineering work, and _obviously_ they do hardware stuff, so they _must_ have done FPGA work at some point! And their stack is open-source! So I can just... see what toolchain and language they're using!

Anyways, turns out they're using Bluespec SystemVerilog, which I had heard about but never looked too deeply into. I dunno why but I have this habit of hearing about things, going off to look at other things, then coming back to that thing I overlooked and realising, oh shit I literally _knew_ that this existed why didn't I look at it sooner.

So! Cantrill literally talked about the state of HDLs! See slide 40:

https://speakerdeck.com/bcantrill/software-co-design-the-coming-golden-age?slide=40

Holy shit?????? From Codex:

```
• Oxide’s public explanation emphasizes stronger types, atomic rules, and reducing verification work. I
  found a direct explanation in Bryan Cantrill’s slides, plus a later talk that adds an important
  qualification.
 
  1. Hardware/software Co-design: The Coming Golden Age — slides 40–42
     This is the clearest source for the original enthusiasm. Cantrill highlights:
      • Strong typing inspired by Haskell and formal specification.
      • Working with atomic rules and interfaces instead of individual signals.
      • Letting the compiler handle more module coordination, reducing verification effort.
      • The compiler becoming open source in early 2020.
 
     He quotes Oxide engineer Arjen Roodselaar: “Bluespec is to SystemVerilog what Rust is to assembly.”
     That captures their motivation, though the compiler doesn’t prove an entire design correct.
 
  2. Cobalt repository
     This shows the practical implementation: Bluespec interfaces and modules used for Oxide’s custom
     logic, with development-board examples using an entirely open source synthesis toolchain. It
     documents usage rather than a detailed language-selection process.
 
  3. Andreessen’s Folly — Jane Street talk, Q&A around 1:08:34
     This qualifies the earlier enthusiasm. Cantrill says he still loves Bluespec, but it lacked the
     support/capability they needed for their high-speed work. He doesn’t explain precisely whether that
     meant compiler performance, ecosystem, integration, staffing, or some combination—so I wouldn’t
     interpret it as proof that BSV inherently produces slow hardware.
```

Yeah and it literally mentions the talk lol. Interesting qualification on the BSV statement -- that it can't do high-speed work. Watching the talk, I assume it means like touching super fast DDR, PCIe interfaces; maybe it just generates bad Verilog for that? Since Cantrill talked about high speed DDR interfaces, NICs, etc. in the talk. I don't know. But, regardless, this is enough motivation to get me to drop my shitty HDL project and to try out BSV.

Now... the bad part is that there doesn't seem to be a great toolchain? There's `bsc` but it's _so_ much more annoying to get something just working than Amaranth. I have to give Amaranth credit for their build system and toolchain it's just so good. Well, nothing that some Rust can't solve later. In particular, I don't like writing `.xdc`s, I wish the toolchain could just figure it out for my board specifically. Also how's the BSV LSP story? Idk but Zed doesn't seem great for it right now.

This also makes me kinda sad that my shitty HDL project was basically useless (since it was basically just a translation of Amaranth to Rust), but that's how it goes. I'd like to use good tools :)

## 14 Nov

My coursework fucking sucks. Anyway working on the page and pair allocator in BSV now. This is really confusing. So, the page allocator really simple - its literally just a bump alloc + free list. very similar to the allocator.rs from IVM. I already wrote this before. The pair alloc is a whole different beast. I need to do some worked examples here.

Assume we are working exclusively in words. We have a page size of 128, so bottom 7 bits of an addr are offsets into the page:
```
             7
          |-----|
0b PP..PP OOOOOOO
   ^^^^^^ ^^^^^^^
   page   offset
```

Note: the last bit actually needs special handling, since we also work in pairs, which come a left and right halves. So in practice we need:
```
             6
          |----|
0b PP..PP OOOOOO H
   ^^^^^^ ^^^^^^ ^
   page   offset half
```

e.g.:
- `0b 00..0010 000000 1` is page ID 0d2 pair offset 0d0 right half
  - page ID `0d2`
  - page pair offset `0d0`
  - half `0d1`
  - page offset = `(page pair offset << 1) + half = 0b0 + 0b1 = 0d1`
- `0b 00..1010 000011 0` is page ID 0d10 pair offset 0d3 left half
  - page ID `0b1010 = 0d10`
  - page pair offset `0b11 = 0d3`
  - half `0d0`
  - page offset = `(page pair offset << 1) + half = 0b110 + 0b0 = 0b110 = 0d6`

### Worked example 1

When we start, the pair alloc has allocated zero pages. So on our first alloc request, we request a page. We get back page ID `0b0011`. So our base addr for any alloc'd pairs is `0b 0011 0000000`. We reserve the top 2 words of the page for allocator metadata: `0b 0011 1111110` and `0b 0011 1111111`. We represent these as `meta[0]` and `meta[1]`. So we get 128 - 2 = 126 usable words, which is 126 / 2 = 63 usable pairs.

Right after getting a page, we allocate the first pair there, and return it to the caller:
- `currentPage: PageId <- 0b0011`
- `nextClean: PagePairOffset <- 0b000001`
  - this is just a cached view of `pageMeta[currentPage].nextClean`
- `pageMeta[0b0011] <- { used: 0d1, freeHead: '1, nextClean: 0b000001 }`
- `returns: PairAddr <- 0b0011 000000`
  - this means caller gets addrs:
    - `0b0011 000000 0`
    - `0b0011 000000 1`
  - IMPORTANT: the caller can ONLY write `Port`s into these addresses, to enforce an invariant when freeing. I'm not sure how to enforce this?
  - The thing with `Port`s: all-ones is an invalid `Port`. So we can use this as a tombstone marker.
  - The caller is responsible for initializing the pair's words after receiving the allocation. They MUST do this, otherwise it fucks up the tombstone guarantee.
    - Maybe we zero-init before giving it, actually? Ehh idk.

We allocate another pair. We have a page, and its next clean address is NOT invalid, so we can bump alloc from it:
- `nextClean <- 0b000010`
- `pageMeta[0b0011] <- { used: 0d2, nextClean: 0b000010 }`

We free the first half of the first pair:
- `heap[page 0b0011, offset 0b0 half 0] <- '1`
  - This relies on the caller NEVER writing all `'1`s into the pairs we give it. Otherwise it could fabricate a deallocated word in a pair.

We free the second half of the first pair:
- `heap[page 0b0011, offset 0b0 half 1] <- '1`

We see that `heap[0b0011, 0b0, 0]`, the other half of this pair, is ALSO `'1` - that means we've previously dealloc'd the other half. And since we've just deallocated this half, that means both halves have been dealloc'd. So we can now return this pair to the free list.

When freeing a pair, we have to check if all the pairs in this page have been deallocated. If so, we can return this page to the page allocator. But in this case we can't.
- `pageMeta[0b0011] <- { used: 0d1, freeHead: 0d0 }`
- `heap[0b0011, 0d0, 0] <- addr of the last free head = '1`

We free the first and second halves of the second pair:
- `pageMeta[0b0011] <- { used: 0d0, freeHead: 0d1 }`

While freeing the second pair, we need to check: have we deallocated all the pairs in this page? We do this using the `used` counter. Here, we see `used: 0d0` after our free, so we dealloc this page:
- `pageAlloc.free(currentPage)`
- `currentPage <- pageIdInvalid`

Note: this is what we need the `used` counter for. If we didn't have it, we'd need to check the length of the free list to see if the `len(free list) == number of clean pairs we alloc'd from this page`. This would require us to do a shitton of pointer chasing, so we just don't.

If we were to allocate from here again, we'd go back to the first step. This whole example only allocates one page, so it's fairly simple.

### Worked example 2

Our page size is 128 words (64 pairs), with 63 pairs allocatable (1 pair used for metadata). So let's assume that we were to allocate 63 pairs:
- `currentPage: PageId <- 0b0011`
- `nextClean: PagePairOffset <- 0b111 111`
- `pageMeta[0b0011] <- { used: 0d63, freeHead: '1, nextClean: 0b111111 }`

Now we allocate the 64th pair. `nextClean = 0b111111`, which means our next allocation would be into the page metadata pair; that's invalid, so instead we allocate a new page, and immediately allocate a pair in it:
- `currentPage <- 0b0100`
- `nextClean: PagePairOffset <- 0b000 001`
- `pageMeta[0b0100] <- { used: 0d1, freeHead: '1, nextClean: 0b000001 }`

So our pages looks like:
- page `0b0011`: 63 pairs alloc'd, no clean pairs, empty free list
- page `0b0100`: 1 pair alloc'd, clean pair ptr at `0b01`, empty free list

Now we free a pair in page `0b0011`, let's say we free both halves of `0d42 = 0b101010`. Once we free this pair, we'd like to reuse it for the next alloc. NOTE: This is a *policy decision*, **not** the mechanism! We could very well keep allocating from page `0b0100`, and it would likely be faster since it's just bump allocs. But it would mean that we get pretty fragmented memory, and we'd need a policy to say: when we've run out of space in a page, we first check if there's any capacity in previous pages, instead of immediately allocating a new page. Maybe revisit this decision? Anyways:
- `currentPage <- 0b0011`
- `partialPage <- 0b0100` to indicate that `0b0100` still has some capacity
- `nextClean: PagePairOffset <- 0d63 = pageMeta[0b0011].nextClean`
  - remember, this is just a cached view of `pageMeta[currentPage].nextClean`
- `heap[0b0011, 0d42, 0] <- pageMeta[0b0011].freeHead = '1`
- `pageMeta[0b0011] <- { used: 0d62, freeHead: 0b101010 }`

We allocate a new pair, popping from the page's free list:
- `returns: PairAddr <- 0b0011 101010`
- `pageMeta[0b0011] <- { used: 0d63, freeHead: '1 }`
- And since we know there are no more usable pairs in this list (`freeHead == '1 && nextClean == '1`), we'll next have to consume capacity from another page:
- `currentPage <- 0b0100`, taken from our `partialPage` we stored earlier
- `nextClean <- pageMeta[0b0100].nextClean`

### Worked example 3

We'll allocate 63 pairs, then another pair, then deallocate all original 63 pairs.

Allocate 63 pairs:
- `currentPage: PageId <- 0b0011`
- `nextClean: PagePairOffset <- 0b111 111`
- `pageMeta[0b0011] <- { used: 0d63, freeHead: '1, nextClean: 0b111111 }`

Allocate 1 pair:
- `currentPage <- 0b0100`
- `nextClean <- 0b000 001`
- `pageMeta[0b0011] <- { used: 0d63, freeHead: '1, nextClean: 0b111111 }`
- `pageMeta[0b0100] <- { used: 0d1, freeHead: '1, nextClean: 0b000001 }`

Deallocate 1st pair of original 63 pairs:
- `currentPage <- 0b0011`
- `nextClean <- 0b111 111`
- `freeHead <- 0b000 000`
- `heap[0b0011, 0b000 000, 0] <- '1`
- `pageMeta[0b0011] <- { used: 0d62, freeHead: 0b000 000, nextClean: 0b111 111 }`
- save that `0b0100` has some space once we've freed everything in `0b0011`:
- `pageMeta[0b0011].nextPartial <- 0b0100`
- `pageMeta[0b0011].prevPartial <- '1`

Deallocate the 2nd pair:
- `freeHead <- 0b000 001`
- `heap[0b0011, 0b000 001, 0] <- 0b000 000` (the prev `freeHead`)
- `pageMeta[0b0011] <- { used: 0d61, freeHead: 0b000 001, nextClean: 0b111 111 }`

And continue until we're deallocing the 63rd pair:
- `used` would now become `0d0`, so we know we've dealloc'd all the pairs in this page
- We don't have to do any work, just `pageAlloc.free(0b0011)`
- And pop off the `partialPages`:
- `currentPage <- pageMeta[0b0011].nextPartial`

### Worked example 4

We'll allocate 63 pairs (page A), another 63 pairs (page B), and another 1 pair (page C). Then free one whole pair in B, and free one whole pair in A. Then we free the other 62 pairs in B. We'll see how the partial page list works. For simplicity:
- `A = 0b0011`
- `B = 0b0100`
- `C = 0b0101`

Allocate 63 in A:
- `pageMeta[A] <- { used: 0d63, freeHead: '1, nextClean: '1 }`

Allocate 63 in B:
- `pageMeta[B] <- { used: 0d63, freeHead: '1, nextClean: '1 }`

Allocate 1 in C:
- `pageMeta[C] <- { used: 0d1, freeHead: '1, nextClean: 0d1 }`
- `currentPage <- C`

Free pair `0d42` in B:
- `pageMeta[B] <- { used: 0d62, freeHead: 0d42, nextClean: '1 }`
- We want to reuse `0d42`'s allocation next:
- `pageMeta[B].nextPartial <- currentPage from last step = C`
- `pageMeta[C].prevPartial <- B`
- `currentPage <- B`

Free pair `0d41` in A:
- `pageMeta[A] <- { used: 0d62, freeHead: 0d41, nextClean: '1 }`
- We want to reuse `0d41`'s allocation next:
- `pageMeta[A].prevPartial <- '1`
- `pageMeta[A].nextPartial <- currentPage from last step = B`
- `pageMeta[B].prevPartial <- A`
- `currentPage <- A`

Free all other 62 pairs in B, ending at freeing `0d62`:
- `pageMeta[B] <- { used: 0d0, freeHead: 0d62, nextClean: '1 }`
- This page is now empty, so we want to free it and continue allocating from `A`:
- `pageAlloc.free(B)`
- At this point in our linked list of partial pages, it goes:
  - `currentPage → A ⇄ B ⇄ C`
- We need to change this to:
  - `currentPage → A ⇄ C`
- `pageMeta[A].nextPartial <- C`
- `pageMeta[C].prevPartial <- A`

---

After working through those worked examples b y myself, I understand how this is gonna work. The only problem is, it doesn't feel like BSV gives me enough tools to implement this safely and sanely. Like, BSV's type system is great (it's Haskell!) and it can do guarded atomic actions, which is great for expressing backpressure and whatnot in hardware. But, there's no (good) LSP, there's no syntax highlighting - I really don't feel like I can work with this. It's so hard to follow the logic. BH isn't any better. GAAAAHHHH. I feel like every solution I think of comes back to writing my own rust HDL layer at some point. Goddamn!!!! The thing is, I know I'm kinda reinventing the wheel here, but every single wheel out there is incredibly jagged, it's closer to a dodecahedron (wait what's a dodecahedron in 2d?) than a circle. Okay, at least bsc looks decent and it has a good type system and whatever... maybe we can make BSV our compile target. I dunno at this point man. The situation with HDLs sucks.

## 21 Nov

leaving links here so I come back later. relating to coroutines in hardware
- https://uwplse.org/2026/03/24/hw-coroutines.html
- https://capra.cs.cornell.edu/latte26/paper/latte26-final31.pdf

## 11 Dec

How would fractional permissions/capabilities work with the inet? The foundation is obvious: if you never give a program an IO handle it can never have any side effects. For a program where the useful work is also the kernel (like just a regular program as exists today), this works fine. You make a file with `File::open(&io, path)` and read with `file.read(&io)`. Any op involves a `&io`, makes sense. But if we expanded this out to a kernel + subprocesses system, we have a little problem. We can't just pass a `&IO` into all processes, since this `&IO` is like a global god object kinda thing. So if a process gets a `&IO` it can mint a `Display`, a `Keyboard`, etc. which isn't ideal. 

The most obvious way to solve this is to say: the kernel (or the first program booted by the machine) gets a `&IO`, and never passes that to untrusted child process nets.

This seems like the most obvious solution, it's literally what we just said: if a process doesn't have a `&IO` it can't do IO. And we wrap stuff which actually does do IO behind structs, and untrusted nets aren't allowed to peer into those wrapper structs. Problems:
- IIUC userland code _could_ still get the `IO` behind a `Display` or whatnot; yes at the type level a `Display` is a `struct? Display(IO)` but at the net level it's still very possible to get the `IO` out.
- In the existing model, any code without `&IO` is guaranteed to be side-effect-free. In this new model, other tokens can also cause side effects (`Display`, `Keyboard`, etc.); so either you accept that, or you make `Display` functions take a `fn acquire(&Display, &IO)`; but now userland needs the `&IO` token which is bad as discussed.

The core constraints here are:
- userland code can do whatever it wants at the net level, but it's impossible for it to mint a new token out of thin air, unless some extrinsic function lets it
- there exists some global value `&IO` which makes any code wielding it omnipotent - therefore it must be carefully controlled
- the first program launched on startup (the kernel) gains the `&IO`, and can choose how it exposes parts of that to untrusted programs

One extra constraint we could add is the concept of privilege levels; we define an extrinsic which can e.g. do display IO from a `&IO`, but this extrinsic can only be called from an active pair which has a kernel privilege (would nodes need the concept of privilege? let's assume we solve that somehow). Then a process can launch subprocesses with a strictly equal or lower privilege level. But tbh this feels like the wrong way to go, and you're recreating x86 privilege rings for no reason other than "that's what we already do". I'm confident that we can express capabilities, sandboxing, and privileges at the net level using linear tokens.

Really, we need some way to hide the IO token from userland, and restrict what they can do with it. But how?

Now we get into the question of, how does a program request certain capabilities from the kernel?
1. At startup

  Since the program is essentially one big flatnet that you can graft, its principal port can accept some extra values like capability objects.

2. Through some kind of arbiter object

  We pass in a proxy/arbiter extrinsic into the grafted net; when the program wants to e.g. access the display, it asks the proxy for an extrinsic value of that display. The kernel can, at runtime, choose to allow or deny its request.

My gut tells me that #2 is better, because #1 would require you to know the full set of capabilities you're giving to the process upfront. This makes sense if you have a Linux capabilities style system (`CAP_NET`, `CAP_ADMIN` etc.), but not if you have more fine grained permissions like reading a file at a specific path, or accessing the 2nd HDMI port's display specifically, or something like that. Although that would mean that process spawning becomes potentially kinda slow - if you have 1 process which dispatches 1000 processes, each of those 1000 would have to go through the arbiter mechanism to gain capabilities. So perhaps a hybrid of 1 and 2? A process can choose to pass capabilities directly through the net's input ports (along with any other data, like arguments or file descriptors or something - I mean we're treating capabilities as values here); then if it needs extra ones, it also gains a kernel capabilitity arbiter value which _might_ mint it a new one.

The next problem I see is that, okay let's say you get this display extrinsic, and it's an `ExtVal` port in the program's net. Or we can imagine it's an `ivm:pair` of some kernel metadata, and an `ExtVal`. I'm thinking, you don't want that `ExtVal` to be an IO handle specifically because of the reasons we've outlined - you can steal it out from the net (the type system is just a suggestion here), and do straight bullshit with it. If you had e.g. the IO handle (label 1) has an ExtFn to mint a Display handle (label 2), then sure the kernel can now turn a &IO into a Display, and pass that to the program, and the program has no way to forge an IO handle back from that.
